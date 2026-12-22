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


def test_importing_pykja_reads_no_config_file(tmp_path):
    import os
    import subprocess
    import sys

    (tmp_path / ".config" / "pykja" / "env").mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if k != "XDG_CONFIG_HOME"}
    env["HOME"] = str(tmp_path)

    result = subprocess.run(
        [sys.executable, "-c", "import pykja.cli, pykja.api, pykja.config"],
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert result.stderr == ""


def test_read_config_undecodable_file_warns_and_returns_empty(capsys):
    config_path().parent.mkdir(parents=True)
    config_path().write_bytes(b"VIKUNJA_TOKEN=\xff\n")

    assert read_config() == {}
    err = capsys.readouterr().err
    assert str(config_path()) in err
    assert "\xff" not in err


def test_read_config_directory_warns_and_returns_empty(capsys):
    config_path().mkdir(parents=True)

    assert read_config() == {}
    assert str(config_path()) in capsys.readouterr().err


def test_write_settings_unreadable_file_raises_config_error():
    import pytest

    from pykja.config import ConfigError

    config_path().mkdir(parents=True)

    with pytest.raises(ConfigError, match="Could not"):
        write_settings({"VIKUNJA_TOKEN": "tk_1"})


def test_read_config_last_duplicate_wins():
    _write("VIKUNJA_TOKEN=old\nVIKUNJA_TOKEN=new\n")

    assert read_config()["VIKUNJA_TOKEN"] == "new"


def test_write_settings_follows_symlink(tmp_path):
    target = tmp_path / "dotfiles" / "pykja-env"
    target.parent.mkdir()
    target.write_text("PYKJA_POLL_INTERVAL=5\n")
    config_path().parent.mkdir(parents=True)
    config_path().symlink_to(target)

    write_settings({"VIKUNJA_TOKEN": "tk_1"})

    assert config_path().is_symlink()
    assert target.read_text() == "PYKJA_POLL_INTERVAL=5\nVIKUNJA_TOKEN=tk_1\n"


def test_empty_environment_value_falls_back_to_file(monkeypatch):
    _write("VIKUNJA_TOKEN=tk_file\n")
    monkeypatch.setenv("VIKUNJA_TOKEN", "")

    assert get_setting("VIKUNJA_TOKEN") == "tk_file"
    assert setting_source("VIKUNJA_TOKEN") == str(config_path())


def test_unreadable_file_warning_is_printed_once(capsys):
    config_path().mkdir(parents=True)

    get_setting("VIKUNJA_URL")
    get_setting("VIKUNJA_TOKEN")

    assert capsys.readouterr().err.count("Warning") == 1


def test_read_config_strips_inline_comments():
    _write(
        "PYKJA_TIMEOUT=5  # seconds\n"
        "VIKUNJA_TOKEN=\"tk_1\" # quoted, then a comment\n"
        "VIKUNJA_URL=\"https://x/a # b\"\n"
        "PYKJA_LOG_LEVEL=a#b\n"
    )

    assert read_config() == {
        "PYKJA_TIMEOUT": "5",
        "VIKUNJA_TOKEN": "tk_1",
        "VIKUNJA_URL": "https://x/a # b",
        "PYKJA_LOG_LEVEL": "a#b",
    }


def test_export_with_tab_is_recognised():
    _write("export\tVIKUNJA_TOKEN=old\n")

    assert read_config() == {"VIKUNJA_TOKEN": "old"}
    write_settings({"VIKUNJA_TOKEN": "new"})
    assert config_path().read_text() == "VIKUNJA_TOKEN=new\n"


def test_write_settings_replaces_quoted_line():
    _write('VIKUNJA_TOKEN="old"\n')

    write_settings({"VIKUNJA_TOKEN": "new"})

    assert config_path().read_text() == "VIKUNJA_TOKEN=new\n"


def test_write_settings_makes_existing_directory_private():
    config_path().parent.mkdir(parents=True, mode=0o755)
    config_path().parent.chmod(0o755)

    write_settings({"VIKUNJA_TOKEN": "tk_1"})

    assert stat.S_IMODE(config_path().parent.stat().st_mode) == 0o700
