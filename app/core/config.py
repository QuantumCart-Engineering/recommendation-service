import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _required(name: str) -> str:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value.strip()


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"Environment variable {name} must be an integer") from exc
    if value <= 0:
        raise RuntimeError(f"Environment variable {name} must be a positive integer")
    return value


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    node_env: str = os.getenv("NODE_ENV", "development")
    port: int = _int("PORT", 8011)

    db_host: str = _required("DB_HOST")
    db_port: int = _int("DB_PORT", 3306)
    db_user: str = _required("DB_USER")
    db_password: str = os.getenv("DB_PASSWORD", "")
    db_name: str = _required("DB_NAME")
    db_connection_limit: int = _int("DB_CONNECTION_LIMIT", 10)
    db_root_user: str = os.getenv("DB_ROOT_USER", "root")
    db_root_password: str = os.getenv("DB_ROOT_PASSWORD", "")

    product_service_url: str = os.getenv("PRODUCT_SERVICE_URL", "http://localhost:8002").rstrip("/")
    order_service_url: str = os.getenv("ORDER_SERVICE_URL", "http://localhost:8004").rstrip("/")

    rabbitmq_url: str = os.getenv("RABBITMQ_URL", "").strip()
    rabbitmq_exchange: str = os.getenv("RABBITMQ_EXCHANGE", "quantumcart.events").strip() or "quantumcart.events"
    rabbitmq_queue: str = os.getenv("RABBITMQ_QUEUE", "quantumcart.recommendations").strip() or "quantumcart.recommendations"
    rabbitmq_retry_delay_ms: int = _int("RABBITMQ_RETRY_DELAY_MS", 30000)
    rabbitmq_max_retries: int = _int("RABBITMQ_MAX_RETRIES", 3)

    redis_enabled: bool = _bool("REDIS_ENABLED", True)
    redis_host: str = os.getenv("REDIS_HOST", "127.0.0.1")
    redis_port: int = _int("REDIS_PORT", 6379)
    redis_password: str = os.getenv("REDIS_PASSWORD", "")
    redis_db: int = int(os.getenv("REDIS_DB", "0") or "0")
    redis_key_prefix: str = os.getenv("REDIS_KEY_PREFIX", "quantumcart:recommendation:")
    redis_ttl_seconds: int = _int("REDIS_TTL_SECONDS", 300)

    jwt_secret: str = os.getenv("JWT_SECRET", "").strip()

    allowed_origins: str = os.getenv("ALLOWED_ORIGINS", "http://localhost:4200,http://localhost:4201")


_settings = None

def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings

class _SettingsProxy:
    def __getattr__(self, name):
        return getattr(get_settings(), name)

settings = _SettingsProxy()
