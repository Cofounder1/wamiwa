"""Sentry error tracking. Off unless WAMIWA_SENTRY_DSN is set.

What reaches Sentry: crashes (the 500s RequestContextMiddleware turns into readable errors), failed scheduled
jobs, and anything else logged at ERROR, each tagged with its request ID so it can be matched to the user's
report and the logs. What does not: request bodies, query strings, cookies, auth headers, user details, SQL
values, local variables, or what is sent to and from Claude. Messages are passed through app.core.pii.redact, so
an email address or a phone, bank, ID or card number in an error message is removed before it leaves the server.
"""
import logging
from typing import Any

from app.api.errors import request_id_var
from app.core import pii
from app.core.config import Settings

log = logging.getLogger("wamiwa")

# Everything Sentry would otherwise collect by default that could hold personal or payment details.
DATA_COLLECTION: dict[str, Any] = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},  # webhook tokens travel in query strings
    "gen_ai": {"inputs": False, "outputs": False},  # moderation and script prompts contain users' posts
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}


def _redact(value: Any) -> Any:
    if isinstance(value, str):
        return pii.redact(value)
    if isinstance(value, dict):
        return {k: _redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


def before_send(event: dict, _hint: dict) -> dict | None:
    request_id = request_id_var.get()
    if request_id != "-":
        event.setdefault("tags", {})["request_id"] = request_id
    for key in ("message", "logentry", "extra"):
        if key in event:
            event[key] = _redact(event[key])
    for exc in (event.get("exception") or {}).get("values") or []:
        if "value" in exc:
            exc["value"] = _redact(exc["value"])
    if "breadcrumbs" in event:
        event["breadcrumbs"] = _redact(event["breadcrumbs"])
    return event


def init_error_tracking(settings: Settings) -> bool:
    """Start Sentry once per process. Returns whether it is on."""
    if not settings.sentry_dsn:
        return False
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration

    if sentry_sdk.get_client().is_active():
        return True  # create_app can run more than once in a process (tests, the CLI)
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.sentry_environment or settings.env,
        release=settings.sentry_release,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        data_collection=DATA_COLLECTION,
        before_send=before_send,
        # Crashes and failed jobs are caught and logged (so the client still gets a clean 500), so a logged ERROR is
        # what becomes an issue. Sentry's own log storage stays off: the logs already live with the host.
        integrations=[LoggingIntegration(level=None, event_level=logging.ERROR)],
        trace_propagation_targets=[],  # no Sentry headers on calls to Flutterwave, PayPal, HeyGen and the rest
    )
    log.warning("Sentry error tracking on (environment %s)", settings.sentry_environment or settings.env)
    return True
