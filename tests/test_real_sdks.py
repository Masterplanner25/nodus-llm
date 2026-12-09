"""Each provider's chat through its real SDK, against a local HTTP server.

test_providers.py uses stand-in clients that accept any argument, so it could not
see anthropic 1.x drop `temperature` (#20). Skipped for an SDK that is not
installed; CI installs both. No API key, and nothing leaves the machine.
"""
from __future__ import annotations

import inspect
import json
import threading
import warnings
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from nodus_llm.failover import FailoverClient
from nodus_llm.profile import CredentialProfile, CredentialStore
from nodus_llm.providers.anthropic import AnthropicProvider
from nodus_llm.providers.compat import OpenAICompatProvider
from nodus_llm.providers.openai import OpenAIProvider

REPLIES = {
    "/v1/messages": {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "m",
        "stop_reason": "end_turn", "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
        "content": [
            {"type": "thinking", "thinking": "", "signature": "s"},
            {"type": "text", "text": "hello"},
        ],
    },
    "/v1/chat/completions": {
        "id": "c", "object": "chat.completion", "created": 1, "model": "m",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": "hello"}}],
    },
}

PROVIDERS = [("anthropic", AnthropicProvider), ("openai", OpenAIProvider),
             ("openai", OpenAICompatProvider)]


@pytest.fixture
def server(monkeypatch):
    """A local API server. Yields (base URL, the request bodies it received)."""
    bodies = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            reply = json.dumps(REPLIES[self.path]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    # AnthropicProvider does not read profile.base_url; the SDK reads this.
    monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
    yield url, bodies
    httpd.shutdown()
    httpd.server_close()


def _provider(sdk, cls, url):
    pytest.importorskip(sdk)
    return cls(CredentialProfile("p", sdk, "dummy", "m", base_url=f"{url}/v1"))


# closes: #20
@pytest.mark.parametrize("sdk, cls", PROVIDERS, ids=lambda v: getattr(v, "__name__", None))
def test_chat_works_through_the_real_sdk(sdk, cls, server):
    url, bodies = server
    provider = _provider(sdk, cls, url)
    client = FailoverClient(CredentialStore(profiles=[provider._profile]), lambda _: provider)
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        text = client.chat([{"role": "system", "content": "be brief"},
                            {"role": "user", "content": "hi"}], max_tokens=64)
    assert text == "hello"
    assert bodies[0].get("temperature") == (None if sdk == "anthropic" else 0.7)


# closes: #20
def test_an_explicit_temperature_on_the_installed_anthropic(server):
    url, bodies = server
    provider = _provider("anthropic", AnthropicProvider, url)
    takes_it = "temperature" in inspect.signature(provider._client.messages.create).parameters
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert provider.chat([{"role": "user", "content": "hi"}], temperature=0.2) == "hello"
    warned = [w for w in caught if "was not sent" in str(w.message)]
    assert bodies[0].get("temperature") == (0.2 if takes_it else None)
    assert len(warned) == (0 if takes_it else 1)
