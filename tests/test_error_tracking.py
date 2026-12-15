"""Sentry: crashes reach it with their request ID, and personal details don't."""
import sentry_sdk
from sentry_sdk.transport import Transport

from app.core.config import Settings
from app.infra.error_tracking import init_error_tracking
from tests.test_resilience import no_raise_client


class Recorder(Transport):
    def __init__(self, options=None):
        super().__init__(options)
        self.events: list[dict] = []

    def capture_envelope(self, envelope):
        self.events += [item.payload.json for item in envelope.items if item.type == "event"]


def test_off_without_a_dsn():
    assert init_error_tracking(Settings(sentry_dsn=None)) is False


async def test_a_crash_reaches_sentry_tagged_and_scrubbed(api, monkeypatch):
    recorder = Recorder()
    real_init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: real_init(**kw, transport=recorder))
    assert init_error_tracking(Settings(sentry_dsn="https://key@o1.ingest.sentry.io/1", env="test"))
    # Assembled here so the values aren't in the source lines Sentry shows around the crash (that's code, not data).
    email, phone, bvn = "ada" + "@example.com", "0803" + "1234567", "2" * 11
    token, session, password = "callback-" + "x1", "session-" + "x2", "hunter-" + "x3"
    try:
        app = api.client._transport.app

        @app.post("/boom-sentry")
        async def boom():
            raise RuntimeError(f"payout to {email} on {phone} failed")

        async with no_raise_client(api) as client:
            r = await client.post(f"/boom-sentry?token={token}", headers={
                "X-Request-ID": "web-sentry-1", "Authorization": f"Bearer {session}"},
                json={"password": password, "bvn": bvn})
        assert r.status_code == 500
        sentry_sdk.flush()
        assert recorder.events
        sent = str(recorder.events)
        for secret in (email, phone, bvn, token, session, password):
            assert secret not in sent, secret
        assert "[email address removed]" in sent and "[phone number removed]" in sent
        assert all(e["tags"]["request_id"] == "web-sentry-1" for e in recorder.events)
        assert recorder.events[0]["environment"] == "test"
    finally:
        sentry_sdk.get_client().close()
        sentry_sdk.init()  # back to a client that sends nothing, for the tests after this one
