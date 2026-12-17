import os
from pathlib import Path
from typing import List


def _load_dotenv() -> None:
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
IS_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))


def _resolve_database_url() -> str:
    raw = os.getenv("DATABASE_URL", "").strip()
    if raw:
        if raw.startswith("postgres://"):
            return "postgresql://" + raw[len("postgres://"):]
        return raw
    if IS_VERCEL:
        return "sqlite:////tmp/zestbasket.db"
    return f"sqlite:///{(BASE_DIR / 'zestbasket.db').as_posix()}"


def _resolve_upload_dir() -> Path:
    custom = os.getenv("UPLOAD_DIR", "").strip()
    if custom:
        return Path(custom)
    if IS_VERCEL:
        return Path("/tmp/uploads")
    return BASE_DIR / "uploads"


class Settings:
    APP_ENV: str = os.getenv("APP_ENV", "development").lower()
    APP_NAME: str = os.getenv("APP_NAME", "ZestBasket")
    IS_VERCEL: bool = IS_VERCEL
    DATABASE_URL: str = _resolve_database_url()

    JWT_SECRET_KEY: str = os.getenv(
        "JWT_SECRET_KEY", "dev-only-change-this-in-production-64chars-minimum-secret-key"
    )
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "10080"))

    ALLOWED_ORIGINS: List[str] = [
        o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()
    ]

    FIREBASE_WEB_API_KEY: str = os.getenv("FIREBASE_WEB_API_KEY", "").strip()
    FIREBASE_PROJECT_ID: str = os.getenv("FIREBASE_PROJECT_ID", "").strip()

    RAZORPAY_KEY_ID: str = os.getenv("RAZORPAY_KEY_ID", "").strip()
    RAZORPAY_KEY_SECRET: str = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
    RAZORPAY_WEBHOOK_SECRET: str = os.getenv("RAZORPAY_WEBHOOK_SECRET", "").strip()

    UPLOAD_DIR: Path = _resolve_upload_dir()
    MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", "5"))

    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "admin@zestbasket.in")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "Admin@ZestBasket2026")

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def firebase_configured(self) -> bool:
        return bool(self.FIREBASE_WEB_API_KEY)

    @property
    def razorpay_configured(self) -> bool:
        return bool(self.RAZORPAY_KEY_ID and self.RAZORPAY_KEY_SECRET)


settings = Settings()
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
