from .configfile import get_setting
from .logger import get_logger


log = get_logger("config")


class ConfigError(RuntimeError):
    """Raised when required runtime configuration is missing."""


PRIORITY_LABELS: dict[int, str] = {
    0: "",
    1: "low",
    2: "medium",
    3: "high",
    4: "urgent",
    5: "DO NOW",
}
PRIORITY_NAMES: dict[str, int] = {v: k for k, v in PRIORITY_LABELS.items() if v}


def require_token() -> str:
    token = get_setting("VIKUNJA_TOKEN")
    if not token:
        log.debug("config_missing_token", env_var="VIKUNJA_TOKEN")
        raise ConfigError("VIKUNJA_TOKEN is unset. Run `pykja config` to set it up.")
    return token


def require_url() -> str:
    base = (get_setting("VIKUNJA_URL") or "").strip().rstrip("/")
    if not base:
        log.debug("config_missing_url", env_var="VIKUNJA_URL")
        raise ConfigError("VIKUNJA_URL is unset. Run `pykja config` to set it up.")
    return base


def request_timeout() -> float:
    raw = get_setting("PYKJA_TIMEOUT") or "30"
    try:
        timeout = float(raw)
    except ValueError as err:
        raise ConfigError("PYKJA_TIMEOUT must be a number of seconds.") from err
    if timeout <= 0:
        raise ConfigError("PYKJA_TIMEOUT must be positive.")
    return timeout
