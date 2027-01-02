"""US-5.6 item 8: an account-wide shared key names its workspace on every call.

Anthropic refuses a key that isn't scoped to a workspace unless the request carries
``anthropic-workspace-id``. These build real SDK clients (no network) and read the headers
they would send."""
import pytest

from visor import create_app
from visor.chat import _client

SHARED = "sk-ant-shared-0123456789"
VISITOR = "sk-ant-visitor-0123456789"
WS = "wrkspc_test0123456789"
HEADER = "anthropic-workspace-id"


@pytest.fixture()
def app_ctx(monkeypatch):
    monkeypatch.setenv("VISOR_ANTHROPIC_API_KEY", SHARED)
    monkeypatch.delenv("VISOR_ANTHROPIC_WORKSPACE_ID", raising=False)
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True})
    with app.app_context():
        yield


def test_shared_key_names_the_workspace(app_ctx, monkeypatch):
    monkeypatch.setenv("VISOR_ANTHROPIC_WORKSPACE_ID", WS)
    assert _client(SHARED).default_headers.get(HEADER) == WS


def test_no_workspace_header_unless_set(app_ctx, monkeypatch):
    assert HEADER not in _client(SHARED).default_headers
    monkeypatch.setenv("VISOR_ANTHROPIC_WORKSPACE_ID", "  ")
    assert HEADER not in _client(SHARED).default_headers


def test_a_visitors_own_key_never_gets_the_workspace(app_ctx, monkeypatch):
    monkeypatch.delenv("VISOR_ANTHROPIC_API_KEY")
    monkeypatch.setenv("VISOR_ANTHROPIC_WORKSPACE_ID", WS)
    assert HEADER not in _client(VISITOR).default_headers


@pytest.mark.parametrize("module", ["visor.propose", "visor.transcript_eval"])
def test_the_scripts_name_the_workspace_too(monkeypatch, module):
    import importlib
    client_from_env = importlib.import_module(module).client_from_env
    monkeypatch.setenv("VISOR_ANTHROPIC_API_KEY", SHARED)
    monkeypatch.setenv("VISOR_ANTHROPIC_WORKSPACE_ID", WS)
    assert client_from_env().default_headers.get(HEADER) == WS
    # The fallback ANTHROPIC_API_KEY is someone else's key: it goes out without the header.
    monkeypatch.delenv("VISOR_ANTHROPIC_API_KEY")
    monkeypatch.setenv("ANTHROPIC_API_KEY", VISITOR)
    assert HEADER not in client_from_env().default_headers
