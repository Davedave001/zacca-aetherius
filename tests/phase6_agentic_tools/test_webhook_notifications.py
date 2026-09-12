"""Build Phase 6g — workflow-native notifications (docs/agentic-tool-platform-plan.md
§5): "instead of relying on underwriters to poll a dashboard."

Runs a REAL local HTTP server on loopback (stdlib `http.server`) and sends real
requests to it over the network stack — not a mocked `urlopen` — so a bug in header
construction, JSON encoding, or retry timing would actually surface here, the same
"verify by running" discipline this session has used throughout.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from zacca_dcs.notifications.webhook import (
    NotificationError,
    generic_payload,
    notify_escalation,
    send_webhook_notification,
    slack_payload,
    teams_payload,
)


class _RecordingServer:
    """A real HTTP server on an OS-assigned loopback port. `responses` lets a test
    script a sequence of status codes (e.g. [500, 500, 200] to exercise retries);
    once exhausted, the last entry repeats."""

    def __init__(self, responses: list[int] | None = None) -> None:
        self.received: list[dict] = []
        self._responses = responses or [200]
        self._lock = threading.Lock()

        received = self.received
        responses_ref = self._responses
        lock = self._lock

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length)
                with lock:
                    index = len(received)
                    received.append(
                        {"path": self.path, "headers": dict(self.headers), "json": json.loads(body)}
                    )
                    status = responses_ref[min(index, len(responses_ref) - 1)]
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, format: str, *args: object) -> None:  # silence stderr spam
                pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        host, port = self._server.server_address
        return f"http://{host}:{port}/webhook"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def server():
    srv = _RecordingServer()
    yield srv
    srv.close()


def test_slack_payload_includes_a_markdown_deep_link() -> None:
    payload = slack_payload("Case B0117 escalated", deep_link="https://console.example/#contradictions")
    assert payload == {"text": "Case B0117 escalated\n<https://console.example/#contradictions|Open in Zacca>"}


def test_slack_payload_without_deep_link() -> None:
    assert slack_payload("hello") == {"text": "hello"}


def test_teams_payload_includes_an_open_uri_action() -> None:
    payload = teams_payload("Case B0117 escalated", deep_link="https://console.example/#contradictions")
    assert payload["@type"] == "MessageCard"
    assert payload["potentialAction"][0]["targets"][0]["uri"] == "https://console.example/#contradictions"


def test_generic_payload() -> None:
    assert generic_payload("hi", deep_link="https://x") == {"text": "hi", "deep_link": "https://x"}


def test_send_webhook_notification_delivers_the_real_payload(server: _RecordingServer) -> None:
    send_webhook_notification(server.url, {"text": "hello world"}, max_retries=0)
    assert len(server.received) == 1
    assert server.received[0]["json"] == {"text": "hello world"}
    assert server.received[0]["headers"]["Content-Type"] == "application/json"


def test_send_webhook_notification_retries_on_failure_then_succeeds() -> None:
    # Constructed with its own `responses` sequence rather than mutating the shared
    # fixture's `_responses` after the fact — that attribute is captured by reference
    # inside the handler's closure at __init__ time, so reassigning it post-hoc
    # (`server._responses = [...]`) silently has no effect on already-running
    # requests, a real bug this test caught in its own first draft.
    srv = _RecordingServer(responses=[500, 500, 200])
    try:
        send_webhook_notification(srv.url, {"text": "retry me"}, max_retries=2, retry_delay_seconds=0.01)
        assert len(srv.received) == 3
    finally:
        srv.close()


def test_send_webhook_notification_raises_after_exhausting_retries() -> None:
    srv = _RecordingServer(responses=[500])
    try:
        with pytest.raises(NotificationError) as exc_info:
            send_webhook_notification(srv.url, {"text": "always fails"}, max_retries=1, retry_delay_seconds=0.01)
        assert len(srv.received) == 2  # 1 initial attempt + 1 retry
        assert srv.url in str(exc_info.value)
    finally:
        srv.close()


def test_send_webhook_notification_raises_on_unreachable_host() -> None:
    with pytest.raises(NotificationError):
        send_webhook_notification(
            "http://127.0.0.1:1/definitely-not-listening", {"text": "x"}, max_retries=0, timeout=1.0
        )


def test_notify_escalation_end_to_end_slack(server: _RecordingServer) -> None:
    notify_escalation(
        webhook_url=server.url,
        platform="slack",
        text="Application B0117 escalated for human review",
        deep_link="https://console.example/#contradictions",
        max_retries=0,
    )
    assert server.received[0]["json"]["text"].startswith("Application B0117 escalated")
    assert "console.example" in server.received[0]["json"]["text"]


def test_notify_escalation_unknown_platform_raises_value_error(server: _RecordingServer) -> None:
    with pytest.raises(ValueError):
        notify_escalation(webhook_url=server.url, platform="pigeon-post", text="x")
    assert server.received == []  # never even attempted to send
