import base64
import html
import re
from datetime import datetime, timezone
from email.mime.text import MIMEText

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.accounts.google_auth import get_google_credentials
from app.accounts.models import Account
from app.tools.gmail.newsletter import is_newsletter
from app.tools.gmail.providers.base import GmailProvider
from app.tools.gmail.schemas import DraftResult, EmailDetail, EmailSummary, SearchCriteria

USER_ID = "me"
MAX_BODY_CHARS = 4000
NEWSLETTER_HEADERS = ["Subject", "From", "Date", "List-Unsubscribe", "List-Unsubscribe-Post", "List-Id"]


def _decode_base64url(data: str) -> str:
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")


def _strip_html(raw_html: str) -> str:
    # Drop <style>/<script> blocks entirely first -- a plain tag-strip leaves their
    # contents (raw CSS/JS) behind as if it were visible text, since only the tags
    # themselves get removed, not what's between them.
    raw_html = re.sub(r"<(style|script)\b[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", raw_html)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_body(payload: dict) -> str:
    body_data = payload.get("body", {}).get("data")
    mime_type = payload.get("mimeType", "")
    if body_data and mime_type == "text/plain":
        return _decode_base64url(body_data)
    if body_data and mime_type == "text/html":
        return _strip_html(_decode_base64url(body_data))

    parts = payload.get("parts") or []
    for part in parts:
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            return _decode_base64url(part["body"]["data"])
    for part in parts:
        if part.get("mimeType") == "text/html" and part.get("body", {}).get("data"):
            return _strip_html(_decode_base64url(part["body"]["data"]))
    for part in parts:
        nested = _extract_body(part)
        if nested:
            return nested
    return ""


def _attachment_names(payload: dict) -> list[str]:
    names = []
    for part in payload.get("parts") or []:
        filename = part.get("filename")
        if filename:
            names.append(filename)
        names.extend(_attachment_names(part))
    return names


def _headers_dict(payload: dict) -> dict[str, str]:
    return {h["name"]: h["value"] for h in payload.get("headers", [])}


def _parse_internal_date(internal_date: str | None) -> datetime:
    if internal_date:
        return datetime.fromtimestamp(int(internal_date) / 1000, tz=timezone.utc)
    return datetime.now(timezone.utc)


class GoogleGmailProvider(GmailProvider):
    """Real Gmail backend, behind the same GmailProvider interface MockGmailProvider
    implements. list/search fetch metadata only (headers + Gmail's own snippet, never
    the body) -- get_message is the only method that fetches and returns a full body,
    and even then it's stripped/truncated.
    """

    def __init__(self, account: Account):
        creds = get_google_credentials(account)
        self._service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        self._label_id_to_name: dict[str, str] | None = None
        self._label_name_to_id: dict[str, str] | None = None

    def _ensure_label_maps(self) -> None:
        if self._label_id_to_name is not None:
            return
        response = self._service.users().labels().list(userId=USER_ID).execute()
        self._label_id_to_name = {}
        self._label_name_to_id = {}
        for label in response.get("labels", []):
            self._label_id_to_name[label["id"]] = label["name"]
            self._label_name_to_id[label["name"]] = label["id"]

    def _label_ids_to_names(self, label_ids: list[str]) -> list[str]:
        self._ensure_label_maps()
        return [self._label_id_to_name.get(lid, lid) for lid in label_ids]

    def _resolve_label_id(self, name: str, create_if_missing: bool) -> str:
        self._ensure_label_maps()
        if name in self._label_name_to_id:
            return self._label_name_to_id[name]
        if name.upper() in self._label_id_to_name:  # system labels: id == uppercase name
            return name.upper()
        if create_if_missing:
            created = (
                self._service.users()
                .labels()
                .create(
                    userId=USER_ID,
                    body={"name": name, "labelListVisibility": "labelShow", "messageListVisibility": "show"},
                )
                .execute()
            )
            self._label_name_to_id[created["name"]] = created["id"]
            self._label_id_to_name[created["id"]] = created["name"]
            return created["id"]
        return name  # let the API reject it if it's genuinely invalid

    def _build_query(self, criteria: SearchCriteria) -> str:
        parts = []
        if criteria.sender:
            parts.append(f"from:{criteria.sender}")
        if criteria.recipient:
            parts.append(f"to:{criteria.recipient}")
        if criteria.label:
            parts.append(f"label:{criteria.label}")
        if criteria.unread is True:
            parts.append("is:unread")
        elif criteria.unread is False:
            parts.append("is:read")
        if criteria.date_from:
            parts.append(f"after:{criteria.date_from.strftime('%Y/%m/%d')}")
        if criteria.date_to:
            parts.append(f"before:{criteria.date_to.strftime('%Y/%m/%d')}")
        if criteria.has_attachment is True:
            parts.append("has:attachment")
        if criteria.important is True:
            parts.append("is:important")
        if criteria.query:
            parts.append(criteria.query)
        return " ".join(parts)

    def _to_summary(self, item: dict) -> EmailSummary:
        payload = item.get("payload", {})
        headers = _headers_dict(payload)
        label_ids = item.get("labelIds", [])
        attachment_names = _attachment_names(payload)
        return EmailSummary(
            id=item["id"],
            thread_id=item.get("threadId", item["id"]),
            sender=headers.get("From", ""),
            subject=headers.get("Subject", "(no subject)"),
            snippet=item.get("snippet", ""),
            date=_parse_internal_date(item.get("internalDate")),
            labels=self._label_ids_to_names(label_ids),
            unread="UNREAD" in label_ids,
            has_attachments=bool(attachment_names),
            attachment_names=attachment_names,
        )

    def search(self, criteria: SearchCriteria) -> list[EmailSummary]:
        query = self._build_query(criteria)
        list_kwargs: dict = {"userId": USER_ID, "maxResults": criteria.max_results}
        if query:
            list_kwargs["q"] = query
        response = self._service.users().messages().list(**list_kwargs).execute()

        summaries = []
        for ref in response.get("messages", []):
            item = (
                self._service.users()
                .messages()
                .get(userId=USER_ID, id=ref["id"], format="metadata", metadataHeaders=NEWSLETTER_HEADERS)
                .execute()
            )
            if criteria.newsletters_only and not is_newsletter(_headers_dict(item.get("payload", {}))):
                continue
            summaries.append(self._to_summary(item))
        return summaries

    def get_message(self, message_id: str) -> EmailDetail | None:
        try:
            item = self._service.users().messages().get(userId=USER_ID, id=message_id, format="full").execute()
        except HttpError as exc:
            if exc.resp.status == 404:
                return None
            raise

        body = _extract_body(item.get("payload", {}))
        if len(body) > MAX_BODY_CHARS:
            body = body[:MAX_BODY_CHARS] + "\n\n[... truncated ...]"
        return EmailDetail(**self._to_summary(item).model_dump(), body=body)

    def get_headers(self, message_id: str) -> dict[str, str]:
        try:
            item = (
                self._service.users()
                .messages()
                .get(userId=USER_ID, id=message_id, format="metadata", metadataHeaders=NEWSLETTER_HEADERS)
                .execute()
            )
        except HttpError as exc:
            if exc.resp.status == 404:
                return {}
            raise
        return _headers_dict(item.get("payload", {}))

    def _modify(self, message_id: str, body: dict) -> bool:
        try:
            self._service.users().messages().modify(userId=USER_ID, id=message_id, body=body).execute()
            return True
        except HttpError as exc:
            if exc.resp.status == 404:
                return False
            raise

    def archive(self, message_id: str) -> bool:
        return self._modify(message_id, {"removeLabelIds": ["INBOX"]})

    def mark_read(self, message_id: str, read: bool) -> bool:
        body = {"removeLabelIds": ["UNREAD"]} if read else {"addLabelIds": ["UNREAD"]}
        return self._modify(message_id, body)

    def add_label(self, message_id: str, label: str) -> bool:
        label_id = self._resolve_label_id(label, create_if_missing=True)
        return self._modify(message_id, {"addLabelIds": [label_id]})

    def remove_label(self, message_id: str, label: str) -> bool:
        label_id = self._resolve_label_id(label, create_if_missing=False)
        return self._modify(message_id, {"removeLabelIds": [label_id]})

    def delete(self, message_id: str) -> bool:
        try:
            self._service.users().messages().trash(userId=USER_ID, id=message_id).execute()
            return True
        except HttpError as exc:
            if exc.resp.status == 404:
                return False
            raise

    def create_draft(
        self, to: str, subject: str, body: str, in_reply_to: str | None = None
    ) -> DraftResult:
        message = MIMEText(body)
        message["to"] = to
        message["subject"] = subject
        draft_body: dict = {"message": {"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()}}

        if in_reply_to:
            try:
                thread = (
                    self._service.users().messages().get(userId=USER_ID, id=in_reply_to, format="minimal").execute()
                )
                draft_body["message"]["threadId"] = thread.get("threadId")
            except HttpError:
                pass

        result = self._service.users().drafts().create(userId=USER_ID, body=draft_body).execute()
        return DraftResult(draft_id=result["id"], to=to, subject=subject)

    def forward(self, message_id: str, to: str, note: str | None = None) -> bool:
        original = self.get_message(message_id)
        if original is None:
            return False

        prefix = f"{note}\n\n" if note else ""
        body_text = (
            f"{prefix}---------- Forwarded message ----------\n"
            f"From: {original.sender}\nSubject: {original.subject}\n\n{original.body}"
        )
        message = MIMEText(body_text)
        message["to"] = to
        message["subject"] = f"Fwd: {original.subject}"
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()

        try:
            self._service.users().messages().send(
                userId=USER_ID, body={"raw": raw, "threadId": original.thread_id}
            ).execute()
            return True
        except HttpError:
            return False

    def send_email(self, to: str, subject: str, body: str) -> bool:
        message = MIMEText(body)
        message["to"] = to
        message["subject"] = subject
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        try:
            self._service.users().messages().send(userId=USER_ID, body={"raw": raw}).execute()
            return True
        except HttpError:
            return False

    def list_labels(self) -> list[str]:
        self._ensure_label_maps()
        return sorted(self._label_name_to_id.keys())
