"""Daily check of the shared Ask Visor key (spec 10, US-10.1).

* Vercel Cron calls ``/api/cron/check-key`` once a day. The check looks up a model with the key,
  which spends no tokens, and records ok or the error. The key itself is never stored or logged.
* While the latest check failed, Ask Visor and the transcript reader answer a calm 503 before the
  visitor's allowance is charged. At most once a minute a request re-checks, so a replaced key
  recovers without waiting for the next cron run.
* A real request that Anthropic refuses as an invalid key records a failure at once.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import anthropic
from flask import Blueprint, jsonify

from .auth import cron_guard
from .models import KeyCheck, db

bp = Blueprint("health", __name__, url_prefix="/api")

UNAVAILABLE = {"error": "key_unavailable", "message": "Ask Visor is unavailable right now. Everything else works."}
RECHECK_AFTER = timedelta(minutes=1)
KEEP = timedelta(days=30)
_KEYISH = re.compile(r"sk-ant-[A-Za-z0-9_\-]+")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)  # SQLite drops the zone


def _record(ok: bool, source: str, code: str | None = None, message: str | None = None) -> KeyCheck:
    if message:
        message = _KEYISH.sub("[key]", message)[:300]
    row = KeyCheck(ok=ok, source=source, error_code=code, message=message)
    db.session.add(row)
    KeyCheck.query.filter(KeyCheck.checked_at < _now() - KEEP).delete(synchronize_session=False)
    db.session.commit()
    return row


def _latest() -> KeyCheck | None:
    return KeyCheck.query.order_by(KeyCheck.checked_at.desc(), KeyCheck.id.desc()).first()


def _failure(e: Exception) -> tuple[str, str]:
    from .chat import _api_error
    body = _api_error(e)[0].get_json()
    return body["error"], body["message"]


def check(source: str) -> KeyCheck | None:
    """Check the shared key now and record the result. None when the site has no shared key."""
    from .chat import MODELS, SHARED_DEFAULT_MODEL, _client, _shared_key
    key = _shared_key()
    if not key:
        return None
    try:
        _client(key).models.retrieve(MODELS[SHARED_DEFAULT_MODEL]["id"])
    except anthropic.APIError as e:
        return _record(False, source, *_failure(e))
    return _record(True, source)


def note(e: Exception) -> None:
    """A real request with the shared key failed: if Anthropic refused the key, say so at once."""
    code, message = _failure(e)
    if code == "invalid_key":
        _record(False, "request", code, message)


def status() -> dict:
    """``key_ok`` (None when never checked), ``failing_since`` and ``key_error`` for /api/chat/config."""
    latest = _latest()
    if latest is None or latest.ok:
        return {"key_ok": None if latest is None else True, "failing_since": None, "key_error": None}
    last_ok = KeyCheck.query.filter_by(ok=True).order_by(KeyCheck.checked_at.desc()).first()
    q = KeyCheck.query.filter_by(ok=False)
    if last_ok is not None:
        q = q.filter(KeyCheck.checked_at > last_ok.checked_at)
    first = q.order_by(KeyCheck.checked_at, KeyCheck.id).first() or latest
    return {"key_ok": False, "failing_since": _aware(first.checked_at).isoformat(),
            "key_error": latest.message or latest.error_code}


def gate():
    """None if Ask Visor may call Anthropic with the shared key, else the calm 503. Call before charging."""
    latest = _latest()
    if latest is None or latest.ok:
        return None
    if _now() - _aware(latest.checked_at) >= RECHECK_AFTER:
        fresh = check("request")
        if fresh is None or fresh.ok:
            return None
    return jsonify(UNAVAILABLE), 503


@bp.route("/cron/check-key", methods=["GET", "POST"])
def check_key():
    if (denied := cron_guard()) is not None:
        return denied
    row = check("cron")
    if row is None:
        return jsonify({"ok": None, "message": "This deployment has no shared key."})
    return jsonify({"ok": row.ok, "error_code": row.error_code, "message": row.message,
                    "checked_at": _aware(row.checked_at).isoformat()})
