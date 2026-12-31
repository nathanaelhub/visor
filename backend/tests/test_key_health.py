"""Spec 10, US-10.1: the shared Ask Visor key is checked every day, and a failing key shows a calm
notice instead of an error. The Anthropic client is the fake from test_chat."""
from datetime import datetime, timedelta, timezone

import anthropic
import httpx2 as httpx
import pytest

from visor.models import ChatUsage, KeyCheck, db

from tests.test_chat import SHARED, SITE, make, reply, shared_ask, text  # noqa: F401  (fixtures)

CRON = {"Authorization": "Bearer cron-secret"}


def auth_error():
    req = httpx.Request("GET", "https://api.anthropic.com/v1/models/x")
    return anthropic.AuthenticationError(
        f"invalid x-api-key {SHARED}", response=httpx.Response(401, request=req), body=None)


@pytest.fixture()
def shared(make, monkeypatch):  # noqa: F811
    monkeypatch.setenv("VISOR_ANTHROPIC_API_KEY", SHARED)
    monkeypatch.setenv("CRON_SECRET", "cron-secret")
    monkeypatch.setenv("VISOR_CHAT_PER_HOUR", "50")
    monkeypatch.setenv("VISOR_CHAT_PER_DAY", "50")
    monkeypatch.setenv("VISOR_CHAT_DAILY_UNITS", "100")
    return make


def test_check_key_needs_the_cron_secret(shared):
    c, _ = shared()
    assert c.post("/api/cron/check-key").status_code == 403
    assert c.post("/api/cron/check-key", headers={"Authorization": "Bearer nope"}).status_code == 403
    assert c.get("/api/cron/check-key", headers=CRON).status_code == 200


def test_check_key_records_ok_and_failure(shared):
    c, fake = shared()
    assert c.get("/api/chat/config").get_json()["key_ok"] is None  # never checked
    fake.error = auth_error()
    r = c.get("/api/cron/check-key", headers=CRON).get_json()
    assert r["ok"] is False and r["error_code"] == "invalid_key"
    cfg = c.get("/api/chat/config").get_json()
    assert cfg["key_ok"] is False and cfg["failing_since"] and cfg["key_error"]
    first = cfg["failing_since"]
    c.get("/api/cron/check-key", headers=CRON)
    assert c.get("/api/chat/config").get_json()["failing_since"] == first  # since the first failure
    fake.error = None
    assert c.get("/api/cron/check-key", headers=CRON).get_json()["ok"] is True
    cfg = c.get("/api/chat/config").get_json()
    assert cfg["key_ok"] is True and cfg["failing_since"] is None and cfg["key_error"] is None
    assert {k.source for k in KeyCheck.query} == {"cron"}


def test_old_checks_are_pruned(shared):
    c, _ = shared()
    db.session.add(KeyCheck(ok=True, source="cron", checked_at=datetime.now(timezone.utc) - timedelta(days=31)))
    db.session.commit()
    c.get("/api/cron/check-key", headers=CRON)
    assert KeyCheck.query.count() == 1


def test_check_never_stores_the_key(shared):
    c, fake = shared()
    fake.error = auth_error()  # Anthropic's message quotes the key back
    c.get("/api/cron/check-key", headers=CRON)
    for k in KeyCheck.query:
        assert SHARED not in f"{k.error_code} {k.message}" and "sk-ant-" not in (k.message or "")
    assert SHARED not in c.get("/api/chat/config").get_data(as_text=True)


def test_config_reports_key_failure(shared):
    c, fake = shared([reply(text("ok"))])
    fake.error = auth_error()
    c.get("/api/cron/check-key", headers=CRON)
    before = ChatUsage.query.count()
    r = shared_ask(c)
    assert r.status_code == 503 and r.get_json()["error"] == "key_unavailable"
    assert r.get_json()["message"] == "Ask Visor is unavailable right now. Everything else works."
    assert ChatUsage.query.count() == before and fake.calls == []  # nobody is charged
    r = c.post("/api/transcript", headers={"Origin": SITE, "X-Forwarded-For": "203.0.113.7"},
               json={"demo": c.get("/api/transcript/demos").get_json()[0]["id"]})
    assert r.status_code == 503 and r.get_json()["error"] == "key_unavailable"
    assert ChatUsage.query.count() == before


def test_a_replaced_key_recovers_without_waiting_for_the_cron(shared):
    c, fake = shared([reply(text("ok"))])
    fake.error = auth_error()
    c.get("/api/cron/check-key", headers=CRON)
    KeyCheck.query.update({KeyCheck.checked_at: datetime.now(timezone.utc) - timedelta(minutes=5)})
    db.session.commit()
    fake.error = None  # the key was replaced in Vercel
    assert shared_ask(c).status_code == 200
    assert c.get("/api/chat/config").get_json()["key_ok"] is True


def test_chat_invalid_key_marks_failing(shared):
    c, fake = shared()
    fake.error = auth_error()
    r = shared_ask(c)
    assert r.status_code == 401
    latest = KeyCheck.query.order_by(KeyCheck.id.desc()).first()
    assert latest.ok is False and latest.source == "request" and latest.error_code == "invalid_key"
    assert c.get("/api/chat/config").get_json()["key_ok"] is False
