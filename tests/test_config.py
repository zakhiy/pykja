import pytest

from pykja.config import ConfigError, require_token, require_url


def test_require_token_raises_config_error_when_missing(monkeypatch):
    monkeypatch.delenv("VIKUNJA_TOKEN", raising=False)

    with pytest.raises(ConfigError, match="VIKUNJA_TOKEN is unset"):
        require_token()


def test_require_url_raises_config_error_when_missing(monkeypatch):
    monkeypatch.delenv("VIKUNJA_URL", raising=False)

    with pytest.raises(ConfigError, match="VIKUNJA_URL is unset"):
        require_url()
