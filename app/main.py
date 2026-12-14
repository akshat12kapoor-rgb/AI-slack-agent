from contextlib import asynccontextmanager
from datetime import datetime, timezone

import structlog
from fastapi import FastAPI
from slack_sdk import WebClient

from app.accounts.google_auth import GoogleAuthExpiredError, get_google_credentials
from app.accounts.registry import get_account_registry
from app.api.routes.chat import router as chat_router
from app.api.routes.workflows import router as workflows_router
from app.config.settings import get_settings
from app.llm.factory import build_llm_client
from app.memory.db import init_db

logger = structlog.get_logger(__name__)


def _check_llm() -> dict:
    settings = get_settings()
    try:
        client = build_llm_client(settings)
        client.chat([{"role": "user", "content": "health-check"}])
        return {"ok": True, "provider": settings.llm_provider, "detail": "reachable"}
    except Exception as exc:  # noqa: BLE001 - surfaced in health response rather than crashing
        return {"ok": False, "provider": settings.llm_provider, "detail": str(exc)}


def _check_google() -> dict:
    registry = get_account_registry()
    accounts = registry.all()
    if not accounts:
        return {"ok": True, "accounts": {}, "detail": "no Google accounts configured"}

    result: dict[str, dict] = {}
    ok = True
    for account in accounts:
        try:
            creds = get_google_credentials(account)
            result[account.id] = {
                "ok": True,
                "email": account.email,
                "expired": bool(creds.expired),
                "expiry": creds.expiry.isoformat() if creds.expiry else None,
            }
        except GoogleAuthExpiredError as exc:
            ok = False
            result[account.id] = {"ok": False, "email": account.email, "detail": str(exc)}
        except Exception as exc:  # noqa: BLE001
            ok = False
            result[account.id] = {"ok": False, "email": account.email, "detail": str(exc)}
    return {"ok": ok, "accounts": result, "detail": "all accounts healthy" if ok else "one or more accounts need attention"}


def _check_slack() -> dict:
    settings = get_settings()
    if not settings.slack_bot_token:
        return {"ok": False, "detail": "missing slack_bot_token"}
    try:
        client = WebClient(token=settings.slack_bot_token)
        response = client.auth_test()
        return {"ok": bool(response.get("ok")), "detail": response.get("user") or "slack authenticated"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "detail": str(exc)}


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("startup_health", checks={
        "llm": _check_llm(),
        "google": _check_google(),
        "slack": _check_slack(),
    })
    yield


def create_app() -> FastAPI:
    fastapi_app = FastAPI(title="Personal AI OS - Core Agent", lifespan=lifespan)

    @fastapi_app.get("/health")
    def health() -> dict:
        llm = _check_llm()
        google = _check_google()
        slack = _check_slack()
        checks = {"llm": llm, "google": google, "slack": slack}
        status = "ok" if all(check["ok"] for check in checks.values()) else "degraded"
        return {"status": status, "checks": checks}

    fastapi_app.include_router(chat_router)
    fastapi_app.include_router(workflows_router)
    return fastapi_app


app = create_app()
