from datetime import datetime, timedelta, timezone

from pydantic import BaseModel

from app.accounts.registry import get_account_registry
from app.config.settings import get_settings
from app.llm.base import LLMClient
from app.llm.factory import build_llm_client
from app.tools.gmail.base import GmailTool
from app.tools.gmail.classification import HeuristicVerdict, classify
from app.tools.gmail.provider_factory import get_gmail_provider
from app.tools.gmail.schemas import EmailList, EmailSummary, FindArgs, SearchCriteria

DEFAULT_LOOKBACK_DAYS = 30
DEFAULT_MAX_RESULTS = 50


def _default_criteria(account: str) -> SearchCriteria:
    now = datetime.now(timezone.utc)
    return SearchCriteria(
        account=account,
        date_from=now - timedelta(days=DEFAULT_LOOKBACK_DAYS),
        max_results=DEFAULT_MAX_RESULTS,
    )


_llm_client: LLMClient = build_llm_client(get_settings())


INVOICE_KEYWORDS = ("invoice", "receipt", "payment due", "bill", "amount due")


def _invoice_heuristic(email: EmailSummary) -> HeuristicVerdict:
    text = f"{email.subject} {email.snippet}".lower()
    if any(keyword in text for keyword in INVOICE_KEYWORDS):
        return HeuristicVerdict.MATCH
    return HeuristicVerdict.NO_MATCH


class FindInvoicesTool(GmailTool):
    name = "gmail_find_invoices"
    description = "Find emails that look like invoices, receipts, or bills for the given account."
    input_schema = FindArgs
    requires_approval = False
    verbs = frozenset({"find"})
    entities = frozenset({"invoice", "receipt", "bill", "payment"})

    def execute(self, args: FindArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        candidates = provider.search(_default_criteria(args.account))
        matches = classify(
            candidates, _invoice_heuristic, "an invoice, receipt, or bill requiring payment", _llm_client
        )
        return EmailList(emails=matches)


TRAVEL_KEYWORDS = (
    "flight",
    "itinerary",
    "boarding pass",
    "confirmation number",
    "reservation",
    "booking confirmation",
)


def _travel_heuristic(email: EmailSummary) -> HeuristicVerdict:
    text = f"{email.subject} {email.snippet}".lower()
    if any(keyword in text for keyword in TRAVEL_KEYWORDS):
        return HeuristicVerdict.MATCH
    return HeuristicVerdict.NO_MATCH


class FindTravelTool(GmailTool):
    name = "gmail_find_travel"
    description = "Find travel-related emails (flights, itineraries, bookings) for the given account."
    input_schema = FindArgs
    requires_approval = False
    verbs = frozenset({"find"})
    entities = frozenset({"travel", "flight", "itinerary", "trip", "booking"})

    def execute(self, args: FindArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        candidates = provider.search(_default_criteria(args.account))
        matches = classify(
            candidates,
            _travel_heuristic,
            "a travel confirmation such as a flight, hotel, or itinerary",
            _llm_client,
        )
        return EmailList(emails=matches)


class FindNewslettersTool(GmailTool):
    name = "gmail_find_newsletters"
    description = "Find newsletter/bulk-mail emails for the given account, detected via List-Unsubscribe headers."
    input_schema = FindArgs
    requires_approval = False
    verbs = frozenset({"find"})
    entities = frozenset({"newsletter", "subscription"})

    def execute(self, args: FindArgs) -> BaseModel:
        # is_newsletter() is fully decisive from headers alone -- no heuristic
        # ambiguity and no LLM fallback needed, so this reuses provider.search()'s
        # own newsletters_only post-filter directly rather than going through
        # classify() at all.
        provider = get_gmail_provider(args.account)
        criteria = _default_criteria(args.account)
        criteria.newsletters_only = True
        return EmailList(emails=provider.search(criteria))


REPLY_KEYWORDS = ("can you", "could you", "please let me know", "let me know", "would you", "?")
NON_REPLY_SENDER_HINTS = ("noreply", "no-reply", "notifications@", "newsletter")


def _requires_reply_heuristic(email: EmailSummary) -> HeuristicVerdict:
    sender_lower = email.sender.lower()
    if any(hint in sender_lower for hint in NON_REPLY_SENDER_HINTS):
        return HeuristicVerdict.NO_MATCH
    text = f"{email.subject} {email.snippet}".lower()
    if any(keyword in text for keyword in REPLY_KEYWORDS):
        return HeuristicVerdict.MATCH
    if email.unread:
        return HeuristicVerdict.AMBIGUOUS
    return HeuristicVerdict.NO_MATCH


class FindRequiresReplyTool(GmailTool):
    name = "gmail_find_requires_reply"
    description = "Find emails that seem to be waiting on a reply from the user, for the given account."
    input_schema = FindArgs
    requires_approval = False
    verbs = frozenset({"find", "reply"})
    entities = frozenset({"reply", "response", "question"})

    def execute(self, args: FindArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        candidates = provider.search(_default_criteria(args.account))
        matches = classify(
            candidates,
            _requires_reply_heuristic,
            "the sender is asking a question or requesting a response from the user",
            _llm_client,
        )
        return EmailList(emails=matches)


DEADLINE_KEYWORDS = ("deadline", "due date", "due by", "submit by", "expires", "expiry")
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _deadline_heuristic(email: EmailSummary) -> HeuristicVerdict:
    text = f"{email.subject} {email.snippet}".lower()
    if any(keyword in text for keyword in DEADLINE_KEYWORDS):
        return HeuristicVerdict.MATCH
    if any(f"by {day}" in text for day in _WEEKDAYS):
        return HeuristicVerdict.AMBIGUOUS
    return HeuristicVerdict.NO_MATCH


class FindDeadlinesTool(GmailTool):
    name = "gmail_find_deadlines"
    description = (
        "Find emails with a deadline or something due, for the given account — including "
        "phrasing that doesn't literally say 'deadline' (e.g. 'let me know by Friday', "
        "'due by the 1st'). Prefer this over gmail_search for anything deadline/due-date "
        "related: gmail_search only matches literal keywords typed into its query, so it "
        "will miss phrasing like that."
    )
    input_schema = FindArgs
    requires_approval = False
    verbs = frozenset({"find"})
    entities = frozenset({"deadline", "due"})

    def execute(self, args: FindArgs) -> BaseModel:
        provider = get_gmail_provider(args.account)
        candidates = provider.search(_default_criteria(args.account))
        matches = classify(
            candidates,
            _deadline_heuristic,
            "the email mentions a deadline or due date the user needs to meet",
            _llm_client,
        )
        return EmailList(emails=matches)


WAITING_RESPONSE_CUTOFF_DAYS = 3


class FindWaitingResponsesTool(GmailTool):
    name = "gmail_find_waiting_responses"
    description = "Find emails the user sent that haven't been replied to yet, for the given account."
    input_schema = FindArgs
    requires_approval = False
    verbs = frozenset({"find"})
    entities = frozenset({"waiting", "response", "reply", "sent"})

    def execute(self, args: FindArgs) -> BaseModel:
        account = get_account_registry().get(args.account)
        provider = get_gmail_provider(args.account)
        candidates = provider.search(
            SearchCriteria(account=args.account, sender=account.email, max_results=DEFAULT_MAX_RESULTS)
        )
        cutoff = datetime.now(timezone.utc) - timedelta(days=WAITING_RESPONSE_CUTOFF_DAYS)

        def _heuristic(email: EmailSummary) -> HeuristicVerdict:
            # Structural, not textual: this is the account owner's own sent mail
            # that's old enough to plausibly still be awaiting a reply. A real
            # provider (step 8) can sharpen this further by checking whether this
            # was genuinely the *last* message in its thread; the mock's
            # flat one-message-per-thread model makes that distinction moot here.
            return HeuristicVerdict.MATCH if email.date < cutoff else HeuristicVerdict.NO_MATCH

        matches = classify(candidates, _heuristic, "waiting on a reply", llm=None)
        return EmailList(emails=matches)


find_invoices_tool = FindInvoicesTool()
find_travel_tool = FindTravelTool()
find_newsletters_tool = FindNewslettersTool()
find_requires_reply_tool = FindRequiresReplyTool()
find_deadlines_tool = FindDeadlinesTool()
find_waiting_responses_tool = FindWaitingResponsesTool()
