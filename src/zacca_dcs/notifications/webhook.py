"""Workflow-native notifications (Build Phase 6g, docs/agentic-tool-platform-plan.md
§5) — "instead of relying on underwriters to poll a dashboard."

Stdlib-only HTTP (`urllib.request`) — no new dependency for a webhook POST a few
dozen lines of stdlib already covers, the same practice this codebase already states
for `governance/consent_store.py`'s SQLite choice. Two real payload formats are
supported (Slack and Microsoft Teams incoming webhooks) since both accept a plain
HTTP POST with a JSON body — no vendor SDK needed for either, and a `"generic"`
platform for a lender's own custom webhook receiver.

Deep-linking: `deep_link` is a caller-supplied, already-complete URL (e.g.
"https://console.zacca.ai/#contradictions", using the console's own hash-based tab
routing) — this module has no notion of the console's routing scheme, it only carries
the URL through into the notification payload.

Signal, not verdict (CLEANROOM.md §3): a notification says "this needs a human's
attention" — it never carries or implies a decision, approval, or score.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any


class NotificationError(RuntimeError):
    """Raised when a webhook POST fails after every retry. A caller that wants
    "best-effort, never block my own work" wraps a call in its own try/except (see
    `Aetherius/console_data.py`'s use of this module) — this function does not
    silently swallow a failure it has no way to judge the importance of itself."""


def slack_payload(text: str, *, deep_link: str | None = None) -> dict[str, Any]:
    """Slack incoming-webhook payload — https://api.slack.com/messaging/webhooks."""
    message = text if not deep_link else f"{text}\n<{deep_link}|Open in Zacca>"
    return {"text": message}


def teams_payload(text: str, *, deep_link: str | None = None) -> dict[str, Any]:
    """Microsoft Teams incoming-webhook MessageCard payload."""
    card: dict[str, Any] = {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        "summary": text,
        "sections": [{"activityTitle": text}],
    }
    if deep_link:
        card["potentialAction"] = [
            {"@type": "OpenUri", "name": "Open in Zacca", "targets": [{"os": "default", "uri": deep_link}]}
        ]
    return card


def generic_payload(text: str, *, deep_link: str | None = None) -> dict[str, Any]:
    """A plain, platform-agnostic payload for a lender's own custom webhook receiver."""
    payload: dict[str, Any] = {"text": text}
    if deep_link:
        payload["deep_link"] = deep_link
    return payload


_PAYLOAD_BUILDERS = {"slack": slack_payload, "teams": teams_payload, "generic": generic_payload}


def send_webhook_notification(
    webhook_url: str,
    payload: dict[str, Any],
    *,
    timeout: float = 5.0,
    max_retries: int = 2,
    retry_delay_seconds: float = 1.0,
) -> None:
    """POST `payload` as JSON to `webhook_url`, retrying up to `max_retries` times on
    a network/HTTP failure. Raises `NotificationError` naming the last failure if
    every attempt fails.
    """
    body = json.dumps(payload).encode("utf-8")
    last_error: BaseException | None = None

    for attempt in range(max_retries + 1):
        request = urllib.request.Request(
            webhook_url, data=body, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                if 200 <= response.status < 300:
                    return
                last_error = NotificationError(f"webhook returned HTTP {response.status}")
        except (urllib.error.URLError, OSError, ValueError) as e:
            last_error = e

        if attempt < max_retries:
            time.sleep(retry_delay_seconds)

    raise NotificationError(
        f"webhook notification to {webhook_url} failed after {max_retries + 1} attempt(s): {last_error}"
    ) from last_error


def notify_escalation(
    *,
    webhook_url: str,
    platform: str,
    text: str,
    deep_link: str | None = None,
    timeout: float = 5.0,
    max_retries: int = 2,
) -> None:
    """Build the right payload for `platform` ("slack" | "teams" | "generic") and
    send it. Raises `ValueError` for an unrecognised platform (a config mistake worth
    surfacing loudly, not silently defaulting to the wrong wire format) and
    `NotificationError` if the send itself fails after retries.
    """
    try:
        builder = _PAYLOAD_BUILDERS[platform]
    except KeyError:
        raise ValueError(
            f"unknown notification platform {platform!r} (expected one of {sorted(_PAYLOAD_BUILDERS)})"
        ) from None
    payload = builder(text, deep_link=deep_link)
    send_webhook_notification(webhook_url, payload, timeout=timeout, max_retries=max_retries)
