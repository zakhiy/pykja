import stat

from pykja import configfile
from pykja.configfile import (
    config_path,
    get_setting,
    read_config,
    setting_source,
    write_settings,
)


def _write(text: str) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_config_path_uses_xdg_config_home(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))

    assert config_path() == tmp_path / "cfg" / "pykja" / "env"


def test_config_path_defaults_to_dot_config(monkeypatch, tmp_path):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))

    assert config_path() == tmp_path / ".config" / "pykja" / "env"


def test_read_config_missing_file_returns_empty():
    assert read_config() == {}


def test_read_config_parses_comments_export_and_quotes():
    _write(
        "# c\n\nexport VIKUNJA_URL=\"https://x/api/v1\"\n"
        "VIKUNJA_TOKEN='tk_1'\nPYKJA_TIMEOUT=5\nnot a setting\n"
    )

    assert read_config() == {
        "VIKUNJA_URL": "https://x/api/v1",
        "VIKUNJA_TOKEN": "tk_1",
        "PYKJA_TIMEOUT": "5",
    }


def test_get_setting_prefers_environment(monkeypatch):
    _write("VIKUNJA_TOKEN=tk_file\n")
    monkeypatch.setenv("VIKUNJA_TOKEN", "tk_env")

    assert get_setting("VIKUNJA_TOKEN") == "tk_env"
    assert setting_source("VIKUNJA_TOKEN") == "environment"


def test_get_setting_falls_back_to_file():
    _write("VIKUNJA_TOKEN=tk_file\n")

    assert get_setting("VIKUNJA_TOKEN") == "tk_file"
    assert setting_source("VIKUNJA_TOKEN") == str(config_path())


def test_setting_source_none_when_unset():
    assert get_setting("VIKUNJA_TOKEN") is None
    assert setting_source("VIKUNJA_TOKEN") is None


def test_write_settings_creates_private_file():
    path = write_settings({"VIKUNJA_URL": "https://x/api/v1", "VIKUNJA_TOKEN": "tk_1"})

    assert path == config_path()
    assert path.read_text() == "VIKUNJA_URL=https://x/api/v1\nVIKUNJA_TOKEN=tk_1\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_write_settings_keeps_other_lines():
    _write("# note\nexport VIKUNJA_TOKEN=old\nPYKJA_POLL_INTERVAL=5\nVIKUNJA_TOKEN=dup\n")

    write_settings({"VIKUNJA_TOKEN": "new", "VIKUNJA_URL": "u"})

    assert config_path().read_text() == (
        "# note\nVIKUNJA_TOKEN=new\nPYKJA_POLL_INTERVAL=5\nVIKUNJA_URL=u\n"
    )


def test_write_settings_leaves_no_temp_files():
    write_settings({"VIKUNJA_TOKEN": "tk_1"})

    assert [p.name for p in config_path().parent.iterdir()] == ["env"]


def test_module_does_not_import_logger():
    assert "logger" not in vars(configfile)
