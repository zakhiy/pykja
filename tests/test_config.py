import pytest

from pykja.config import ConfigError, request_timeout, require_token, require_url


def test_require_token_raises_config_error_when_missing(monkeypatch):
    monkeypatch.delenv("VIKUNJA_TOKEN", raising=False)

    with pytest.raises(ConfigError, match="VIKUNJA_TOKEN is unset"):
        require_token()


def test_require_url_raises_config_error_when_missing(monkeypatch):
    monkeypatch.delenv("VIKUNJA_URL", raising=False)

    with pytest.raises(ConfigError, match="VIKUNJA_URL is unset"):
        require_url()


def test_request_timeout_defaults_to_30_seconds(monkeypatch):
    monkeypatch.delenv("PYKJA_TIMEOUT", raising=False)

    assert request_timeout() == 30


def test_request_timeout_rejects_invalid_values(monkeypatch):
    monkeypatch.setenv("PYKJA_TIMEOUT", "nope")

    with pytest.raises(ConfigError, match="PYKJA_TIMEOUT must be a number"):
        request_timeout()


def test_require_url_strips_trailing_slash(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "https://vikunja.example.com/api/v1/ ")
    assert require_url() == "https://vikunja.example.com/api/v1"


def test_require_token_reads_config_file():
    from pykja.configfile import write_settings

    write_settings({"VIKUNJA_TOKEN": "tk_file"})

    assert require_token() == "tk_file"


def test_unset_settings_suggest_config_command():
    with pytest.raises(ConfigError, match="Run `pykja config`"):
        require_token()
    with pytest.raises(ConfigError, match="Run `pykja config`"):
        require_url()
