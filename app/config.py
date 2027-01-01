"""Central configuration — everything environment-driven so the same code
runs locally (SQLite), on the Kimi preview, and on SmarterASP (MySQL)."""
import os
import secrets


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


class Settings:
    # Database: sqlite by default; set DATABASE_URL=mysql+asyncmy://user:pass@host/db on SmarterASP
    DATABASE_URL: str = _env("DATABASE_URL", "sqlite+aiosqlite:///./cheontec.db")

    # Auth
    JWT_SECRET: str = _env("JWT_SECRET") or secrets.token_hex(32)
    JWT_TTL_HOURS: int = int(_env("JWT_TTL_HOURS", "72"))

    # Brand / site
    SITE_NAME: str = _env("SITE_NAME", "CheonTec Innovations Ltd")
    SITE_URL: str = _env("SITE_URL", "https://cheontec.com")
    SUPPORT_EMAIL: str = _env("SUPPORT_EMAIL", "info@cheontec.com")
    WHATSAPP_NUMBER: str = _env("WHATSAPP_NUMBER", "")  # e.g. 2567XXXXXXXX

    # First-run admin account (change after first login!)
    ADMIN_EMAIL: str = _env("ADMIN_EMAIL", "admin@cheontec.com")
    ADMIN_PASSWORD: str = _env("ADMIN_PASSWORD", "changeme-please")

    # Email: console by default (prints to log). Set SMTP_URL for real sending:
    # SMTP_URL=smtp://user:pass@smtp.host:587
    SMTP_URL: str = _env("SMTP_URL")
    MAIL_FROM: str = _env("MAIL_FROM", SUPPORT_EMAIL or "no-reply@cheontec.com")

    # Payments — pluggable. Manual mobile money works with zero setup.
    MOMO_MERCHANT_NUMBER: str = _env("MOMO_MERCHANT_NUMBER", "")  # e.g. MTN merchant code
    MOMO_MERCHANT_NAME: str = _env("MOMO_MERCHANT_NAME", "CheonTec Innovations Ltd")
    FLW_SECRET_KEY: str = _env("FLW_SECRET_KEY")       # Flutterwave (optional, later)
    FLW_WEBHOOK_HASH: str = _env("FLW_WEBHOOK_HASH")
    PESAPAL_CONSUMER_KEY: str = _env("PESAPAL_CONSUMER_KEY")   # Pesapal (optional, later)
    PESAPAL_CONSUMER_SECRET: str = _env("PESAPAL_CONSUMER_SECRET")

    # Domain registrar — manual fulfilment by default.
    REGISTRAR_PROVIDER: str = _env("REGISTRAR_PROVIDER", "manual")  # manual | domainnameapi
    DNA_API_USER: str = _env("DNA_API_USER")   # DomainNameAPI (optional, later)
    DNA_API_PASS: str = _env("DNA_API_PASS")


settings = Settings()
