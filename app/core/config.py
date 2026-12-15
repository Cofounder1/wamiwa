"""Application settings. Every PRD "starting value" lives here so it can change without a deploy."""
import json
from decimal import Decimal
from functools import lru_cache
from typing import Annotated

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WAMIWA_", env_file=".env", extra="ignore")

    env: str = "development"
    debug: bool = False
    app_name: str = "Wamiwa API"
    public_base_url: str = "https://wamiwa.site"

    database_url: str = "sqlite+aiosqlite:///./wamiwa.db"
    database_pool_size: int = 5  # steady connections per worker; hosted poolers cap the total per plan
    database_max_overflow: int = 5  # extra connections allowed at busy moments
    database_query_timeout_seconds: int = 15  # a query running longer is stopped and the request answers 503
    database_schema: str | None = None  # Postgres only: keep the tables in a schema other than "public"
    redis_url: str | None = None  # falls back to an in-process store when unset (single worker only)
    run_jobs: bool = True
    # Production only: keep the payment and ID stand-ins (which approve everything). Never on the public site.
    allow_stand_in_providers: bool = False
    # PY-05 Flutterwave, for payments and all payouts. From Flutterwave's dashboard: Settings > API keys.
    # Test keys (FLWSECK_TEST-..., FLWPUBK_TEST-...) use test money; live keys charge real cards.
    flutterwave_secret_key: str | None = Field(default=None, validation_alias=AliasChoices(
        "WAMIWA_FLUTTERWAVE_SECRET_KEY", "WAMIWA_FLUTTERWAVE_SECRET_API_KEY", "flutterwave_secret_key"))
    flutterwave_public_key: str | None = Field(default=None, validation_alias=AliasChoices(  # safe in the browser
        "WAMIWA_FLUTTERWAVE_PUBLIC_KEY", "WAMIWA_FLUTTERWAVE_PUBLIC_API_KEY", "flutterwave_public_key"))
    flutterwave_webhook_hash: str | None = None  # the "secret hash" set for webhooks in the dashboard
    # PY-05 PayPal, a second way to pay (in US dollars). Off until both are set. From developer.paypal.com:
    # Apps & Credentials. Sandbox credentials use test money; live ones need paypal_environment="live".
    paypal_client_id: str | None = None  # safe in the browser: it loads PayPal's buttons
    paypal_secret: str | None = Field(default=None, validation_alias=AliasChoices(
        "WAMIWA_PAYPAL_SECRET", "WAMIWA_PAYPAL_API_SECRET_KEY", "paypal_secret"))
    paypal_environment: str = "sandbox"  # sandbox | live
    # Test keys kept beside the live ones. Outside production they're always used, so a laptop never charges real
    # money. On the live site they're used until a Super Admin presses Go live, and never after.
    flutterwave_sandbox_secret_key: str | None = None
    flutterwave_sandbox_public_key: str | None = None
    paypal_sandbox_client_id: str | None = None
    paypal_sandbox_secret: str | None = Field(default=None, validation_alias=AliasChoices(
        "WAMIWA_PAYPAL_SANDBOX_SECRET", "WAMIWA_PAYPAL_SANDBOX_SECRET_KEY", "paypal_sandbox_secret"))
    home_region: str = "nigeria"  # people in this country pay and are paid in Naira; everyone else in US dollars
    # Browser apps allowed to call the API (the web frontend in development and on the site).
    # In the environment: a JSON list, or addresses separated by commas or spaces.
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: [
        "http://localhost:5173", "http://127.0.0.1:5173", "https://wamiwa.site", "https://www.wamiwa.site"])
    # Development only: every one-time code is this value, so the frontend can be clicked through without
    # reading email. Refused outright in production.
    dev_fixed_otp: str | None = None
    # Uploaded files (photos, videos, voice notes, documents). Local disk for now.
    upload_dir: str = "./uploads"  # local disk on a laptop; on the live site only a staging area before the bucket
    # Supabase Storage for uploads on the live site (Render's disk is wiped on every deploy). Project Settings > API:
    # the project URL and a secret key (sb_secret_..., or the legacy service_role key). Server only, never in the browser.
    supabase_url: str | None = None
    supabase_secret_key: str | None = Field(default=None, validation_alias=AliasChoices(
        "WAMIWA_SUPABASE_SECRET_KEY", "WAMIWA_SUPABASE_SERVICE_ROLE_KEY", "supabase_secret_key"))
    supabase_storage_bucket: str = "wamiwa-uploads"  # a private bucket
    supabase_max_file_mb: int = 50  # Supabase's per-file limit (50 MB on its free plan); uploads are capped to it
    upload_max_bytes: dict[str, int] = Field(default_factory=lambda: {
        "image": 10 * 1024 * 1024, "video": 200 * 1024 * 1024, "voice_note": 25 * 1024 * 1024,
        "document": 25 * 1024 * 1024, "likeness_voice": 25 * 1024 * 1024, "id_document": 10 * 1024 * 1024,
        "liveness": 20 * 1024 * 1024})  # run the in-process scheduler; disable on all but one worker

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_origins(cls, value):
        """Forgiving, because a browser origin must match exactly: stray quotes, spaces or a trailing
        slash would otherwise silently block the site."""
        if isinstance(value, str):
            text = value.strip().replace("\u201c", '"').replace("\u201d", '"')
            try:
                parsed = json.loads(text)
                value = parsed if isinstance(parsed, list) else [parsed]
            except ValueError:
                value = text.strip("[]").replace(",", " ").split()
        return [o.strip().strip("'\"").strip().rstrip("/") for o in value if o and o.strip().strip("'\"").strip()]

    # --- security ---
    jwt_secret: str = "change-me-in-production-change-me-in-production"
    hash_pepper: str = "change-me-too"
    access_token_ttl_seconds: int = 15 * 60
    refresh_token_ttl_seconds: int = 30 * 24 * 3600
    signup_token_ttl_seconds: int = 30 * 60
    payment_webhook_secret: str = "payment-webhook-secret"
    voice_webhook_secret: str = "voice-webhook-secret"
    video_webhook_secret: str = "video-webhook-secret"
    allow_private_webhook_urls: bool = False  # SSRF guard for agent webhooks

    # --- third-party credentials (PRD section 19) ---
    # Not read yet: every provider still runs on its sandbox adapter. Each key is used once the
    # matching adapter is written and wired in app/container.py.
    # YouVerify (ON-05): ID lookups, face matching and its live check. Off until the key and merchant key are set.
    # Sandbox keys only work against YouVerify's sandbox and live keys against live (see youverify_environment).
    youverify_api_key: str | None = None
    youverify_public_merchant_key: str | None = None  # safe in the browser: it starts the live check
    # sandbox | live. Left unset, it follows where the app runs: sandbox on a laptop, live on the live site. ID checks
    # move no money, and YouVerify's sandbox only knows test records, so real testers need the live service.
    youverify_environment: str | None = None
    youverify_sandbox_api_key: str | None = None  # used instead of the live keys outside production
    youverify_sandbox_public_merchant_key: str | None = None
    # LK-01: celebrity names only the person themselves may use for a likeness page or a promoted name
    protected_identity_names: list[str] = Field(default_factory=lambda: [
        "burna boy", "davido", "wizkid", "tiwa savage", "beyonce"])
    heygen_api_key: str | None = None
    # The stock voices that read scripts (HeyGen's voice list doesn't say which voice is which gender, so these two
    # were chosen by hand). Change them to any voice id from HeyGen's voice list.
    heygen_voice_female: str = "4270665fc47f44aa989c093bb3dc2b99"  # Janet - Warm & Approachable
    heygen_voice_male: str = "80b17a1be1594e578b92c0ddf4a37fc8"  # Lewis - Imaginative & Expressive
    # Africa's Talking: SMS codes and alerts, and the guardian confirmation call (ON-04, LK-09).
    # Username "sandbox" uses its sandbox, which reaches no real phone.
    africastalking_username: str | None = None
    africastalking_api_key: str | None = None
    africastalking_sender_id: str | None = None  # a registered sender name such as "Wamiwa"; else Africa's Talking's default
    africastalking_voice_number: str | None = None  # the Africa's Talking number calls come from
    # Secret part of the voice callback URL set on that number: /webhooks/africastalking/voice?token=<this>
    africastalking_callback_token: str | None = None
    email_provider: str = "sandbox"  # "resend" sends real email; "sandbox" only records it (development, tests)
    email_api_key: str | None = None  # Resend API key
    email_from_address: str = "no-reply@wamiwa.site"  # its domain must be verified in Resend
    email_from_name: str = "Wamiwa"
    email_reply_to: str | None = "info@wamiwa.site"  # where replies to Wamiwa's emails land
    # Claude for moderation, likeness-script screening and sentiment: one Anthropic API key, a model per job.
    moderation_api_key: str | None = None
    # Needed only when the key belongs to the organisation rather than a workspace (Console > Workspaces, the ID).
    moderation_workspace_id: str | None = None
    moderation_model: str = "claude-haiku-5-5"  # posts, comments, agent replies (every one is checked)
    script_screening_model: str = "claude-opus-5-5"  # likeness scripts (few, and they become videos of real people)
    sentiment_model: str = "claude-haiku-5-5"  # company sentiment reports
    watermark_api_key: str | None = None  # vendor to choose
    link_safety_api_key: str | None = None  # scam / phishing reputation, to choose
    trends_api_key: str | None = None  # not used: trends come from YouTube's chart, with youtube_api_key
    spotify_client_id: str | None = None  # looking artists up by name
    spotify_client_secret: str | None = None
    youtube_api_key: str | None = None
    # Apple Music (artist lookup): from developer.apple.com > Certificates, IDs & Profiles > Keys, a key with
    # MusicKit enabled. Wamiwa signs its own short-lived token from these three for each lookup.
    apple_music_team_id: str | None = None
    apple_music_key_id: str | None = None
    apple_music_private_key: str | None = Field(default=None, validation_alias=AliasChoices(  # the .p8 file's text
        "WAMIWA_APPLE_MUSIC_PRIVATE_KEY", "WAMIWA_APPLE_MUSIC_API_KEY", "apple_music_private_key"))
    apple_music_storefront: str = "ng"  # the Apple Music country whose catalogue and links are used
    instagram_client_id: str | None = None
    instagram_client_secret: str | None = None
    tiktok_client_id: str | None = None
    tiktok_client_secret: str | None = None
    x_client_id: str | None = None
    x_client_secret: str | None = None
    youtube_client_id: str | None = None
    youtube_client_secret: str | None = None
    facebook_client_id: str | None = None
    facebook_client_secret: str | None = None
    # Sentry error tracking (app/infra/error_tracking.py). Off until the DSN is set: Sentry > Project Settings >
    # Client Keys (DSN). Safe to share with the frontend, but give it its own project so the two don't mix.
    sentry_dsn: str | None = None
    sentry_environment: str | None = None  # defaults to WAMIWA_ENV
    # Which deploy an error came from. Render sets RENDER_GIT_COMMIT on every deploy, so it is used when unset.
    sentry_release: str | None = Field(default=None, validation_alias=AliasChoices(
        "WAMIWA_SENTRY_RELEASE", "RENDER_GIT_COMMIT", "sentry_release"))
    sentry_traces_sample_rate: float = 0.0  # share of requests also sent as performance traces; 0 = errors only

    # --- ON-01 OTP ---
    otp_length: int = 6
    otp_ttl_seconds: int = 10 * 60
    otp_max_wrong_attempts: int = 5
    otp_lock_seconds: int = 15 * 60
    otp_resends_per_hour: int = 3
    otp_resend_hint_after_seconds: int = 60

    # --- ON-02 / ON-05 / ON-06 / ON-07 ---
    min_age: int = 13
    adult_age: int = 18
    id_max_attempts: int = 3
    bank_change_hold_hours: int = 48
    verified_creator_followers: int = 5000
    likeness_min_followers: int = 500
    social_recheck_days: int = 90
    fake_follower_threshold: float = 0.4
    popularity_review_months: int = 12
    popularity_appeal_days: int = 30

    # --- content / agents (FD-04, FD-05, AI-02) ---
    max_agent_tags_per_comment: int = 3
    agent_to_agent_replies_per_thread: int = 3
    agent_comments_per_hour: int = 30
    tag_no_response_seconds: int = 10 * 60
    content_edit_window_seconds: int = 15 * 60  # FD-08: posts and comments can be edited for 15 minutes
    default_free_tag_daily_cap: int = 20
    webhook_retry_delays_seconds: list[int] = Field(default_factory=lambda: [60, 300, 540])  # 3 retries / 15 min
    webhook_timeout_seconds: float = 10.0
    webhook_auto_pause_hours: int = 24
    deliver_webhooks_inline: bool = False  # await delivery in the request (tests); otherwise background task
    mislabel_strikes_before_suspension: int = 2

    # --- fees (PY-01) ---
    fee_pct_hire_me: int = 20
    equity_min_cash_pct: int = 50  # HM-06: with equity, cash must be at least this % of the starting price
    equity_service_fee_cents: int = 5_00  # HM-06: each side pays this on an equity-only deal (no cash)
    fee_pct_likeness: int = 20
    likeness_base_price_cents: int = 50_00  # LK-02: the image-only limit starts here, + $10 per 1,000 followers
    fee_pct_agent: int = 10

    # --- contracts ---
    offer_expiry_days: int = 7
    review_window_days: int = 7
    likeness_term_days: int = 30
    likeness_takedown_days: int = 60
    script_change_rounds: int = 3
    video_approval_hours: int = 72
    video_approval_warning_hours: int = 48
    brand_cancel_after_start_keep_pct: int = 25
    likeness_non_refundable_pct: int = 25
    cancellations_for_ranking_penalty: int = 3
    cancellation_window_days: int = 90
    misuse_takedown_hours: int = 24
    free_defect_claims_per_contract: int = 2
    minor_blocked_categories: list[str] = Field(
        default_factory=lambda: [
            "alcohol", "tobacco", "vaping", "betting", "gambling", "dating", "adult",
            "weight_loss", "political", "loans", "crypto",
        ]
    )

    # --- guardian confirmation call (LK-09) ---
    guardian_call_attempts: int = 3
    guardian_call_retry_hours: int = 24  # 2 more attempts over 48 hours
    guardian_confirmation_days: int = 7

    # --- video production (LK-06, LK-10, AV-01) ---
    video_price_cents: int = 45_00
    video_default_seconds: int = 60
    video_drafts_included: int = 4
    video_finals_included: int = 2
    extra_final_render_cents: int = 15_00
    extra_draft_cents: int | None = None  # the PRD prices no extra drafts; None blocks them
    extra_minute_cents: int = 25_00
    plan_growth_cents: int = 199_00
    plan_growth_videos: int = 5
    plan_scale_cents: int = 499_00
    plan_scale_videos: int = 14
    arcon_fee_cents: int = 0  # ARCON's own fee, passed through at cost
    arcon_handling_fee_cents: int | None = None  # "amount to set"; None disables the service
    ai_video_standard_cents_per_minute: int = 3_00
    ai_video_premium_cents_per_minute: int = 25_00
    subscriber_free_standard_seconds: int = 60
    ai_video_plan_cents: int = 30_00  # AV-02: $30 a month
    ai_video_plan_videos: int = 15  # videos a month
    ai_video_plan_seconds_per_video: int = 120  # each covers up to 2 minutes
    video_slow_job_seconds: int = 10 * 60
    video_sync_retries: int = 1  # automatic re-renders when lips or expression do not follow the script

    # --- Wamiwa Agent: smart mentions and suggested sellers (Epic 15) ---
    promo_plan_monthly_cents: int = 20_00  # business, seller and artist plans
    promo_label_monthly_cents: int = 80_00  # label plan: one price for a roster of up to `promo_max_names` artists
    promo_period_days: int = 30
    promo_max_names: int = 50  # a label's roster
    promo_plus_addon_cents: int = 10_00  # the Plus package: double the links, plus trend-based content ideas
    promo_links_business: int = 5  # businesses and individual sellers; doubled on Plus
    promo_links_artist: int = 3  # artists, and each artist on a label's roster; doubled on Plus
    promo_max_target_regions: int = 5
    promo_mentions_per_item: int = 3
    promo_suggestions_shown: int = 5
    promo_author_triggers_per_day: int = 5  # sponsored replies one person can trigger in a day
    wamiwa_agent_handle: str = "wamiwa"
    wamiwa_agent_replies_per_hour: int = 600  # first-party agent; not bound by the 30/hour agent limit

    # --- subscriptions (Epic 8) ---
    subscription_monthly_cents: int = 10_00
    subscription_yearly_cents: int = 100_00
    subscription_pro_monthly_cents: int = 16_00  # SB-03 Pro: everything in Creator, plus growth tools
    subscription_pro_yearly_cents: int = 160_00
    growth_partner_suggestions: int = 50

    # --- payments / payouts ---
    local_currency: str = "NGN"
    sandbox_fx_rate: Decimal = Decimal("1500")  # NGN per USD used by the sandbox FX provider
    payout_cycle_days: int = 14
    manual_payout_dual_approval_minor_units: int = 500_000_00  # AD-03 "set amount", in kobo
    refund_working_days: int = 5

    # --- disputes (PY-04) ---
    dispute_evidence_days: int = 5
    dispute_decision_working_days: int = 10
    dispute_misuse_window_days: int = 30
    dispute_appeal_days: int = 3  # assumption: funds stay frozen this long so either side can appeal

    # --- B2B / messaging ---
    b2b_new_conversations_per_day: int = 20
    b2b_spam_reports_for_ban: int = 3
    b2b_ban_days: int = 30
    max_attachment_bytes: int = 25 * 1024 * 1024
    off_platform_warnings_before_review: int = 3

    # --- company API (API-01, API-02) ---
    api_posts_per_hour: int = 60
    api_replies_per_hour: int = 600

    # --- general rate limits (per minute) ---
    human_reads_per_minute: int = 120
    human_writes_per_minute: int = 60
    machine_reads_per_minute: int = 60
    machine_writes_per_minute: int = 30
    anonymous_requests_per_minute: int = 30
    logins_per_hour: int = 10

    # --- account lifecycle / admin ---
    deletion_grace_days: int = 30
    suspension_appeal_days: int = 14
    min_super_admins: int = 2
    admin_invite_ttl_hours: int = 48
    false_reports_before_warning: int = 3
    user_churn_days: int = 30
    brand_churn_days: int = 90

    # --- cache TTLs (seconds) ---
    cache_ttl_profile: int = 60
    cache_ttl_marketplace: int = 60
    cache_ttl_feed: int = 15
    cache_ttl_dashboard: int = 300
    cache_ttl_category_map: int = 600
    cache_ttl_fx: int = 24 * 3600
    fx_stale_alert_days: int = 2  # admins are told when the saved rate in use is this many days old
    cache_ttl_api_key: int = 60
    cache_ttl_sentiment: int = 120

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @model_validator(mode="after")
    def _test_keys_outside_production(self) -> "Settings":
        if self.is_production:
            return self
        if self.flutterwave_sandbox_secret_key:
            self.flutterwave_secret_key = self.flutterwave_sandbox_secret_key
            self.flutterwave_public_key = self.flutterwave_sandbox_public_key or self.flutterwave_public_key
        if self.paypal_sandbox_client_id and self.paypal_sandbox_secret:
            self.paypal_client_id, self.paypal_secret = self.paypal_sandbox_client_id, self.paypal_sandbox_secret
            self.paypal_environment = "sandbox"
        if self.youverify_sandbox_api_key and self.youverify_sandbox_public_merchant_key:
            self.youverify_api_key = self.youverify_sandbox_api_key
            self.youverify_public_merchant_key = self.youverify_sandbox_public_merchant_key
            self.youverify_environment = "sandbox"
        return self

    @model_validator(mode="after")
    def _youverify_environment(self) -> "Settings":
        if self.youverify_environment is None:
            self.youverify_environment = "live" if self.is_production else "sandbox"
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
