from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.secrets import (
    MissingSecretError,
    build_pass_cli_command,
    child_environ,
    declared_new_secret_names,
    find_pass_cli,
    require_new_secrets,
    resolve_child_command,
    run_with_secrets,
)
from app.settings import Settings, clear_settings_cache, get_settings


def test_declared_names_skip_comments_and_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / ".env.pass"
    path.write_text(
        "# comment\n\nNEW_API_KEY=pass://Personal/item/NEW_API_KEY\n",
        encoding="utf-8",
    )
    assert declared_new_secret_names(path) == ["NEW_API_KEY"]


def test_missing_required_new_secret_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / ".env.pass"
    path.write_text("NEW_API_KEY=pass://Personal/item/NEW_API_KEY\n", encoding="utf-8")
    with pytest.raises(MissingSecretError, match="missing or empty: NEW_API_KEY"):
        require_new_secrets(env_file=path, environ={})


def test_empty_required_new_secret_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / ".env.pass"
    path.write_text("NEW_API_KEY=pass://Personal/item/NEW_API_KEY\n", encoding="utf-8")
    with pytest.raises(MissingSecretError, match="missing or empty: NEW_API_KEY"):
        require_new_secrets(env_file=path, environ={"NEW_API_KEY": ""})


def test_unresolved_pass_reference_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / ".env.pass"
    path.write_text("NEW_API_KEY=pass://Personal/item/NEW_API_KEY\n", encoding="utf-8")
    with pytest.raises(MissingSecretError, match="still a pass:// reference"):
        require_new_secrets(
            env_file=path,
            environ={"NEW_API_KEY": "pass://Personal/item/NEW_API_KEY"},
        )


def test_resolved_new_secret_is_accepted(tmp_path: Path) -> None:
    path = tmp_path / ".env.pass"
    path.write_text("NEW_API_KEY=pass://Personal/item/NEW_API_KEY\n", encoding="utf-8")
    require_new_secrets(env_file=path, environ={"NEW_API_KEY": "resolved-value"})


def test_no_pass_file_requires_nothing(tmp_path: Path) -> None:
    require_new_secrets(env_file=tmp_path / ".env.pass", environ={})


def test_settings_reads_resolved_secret_from_process_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("LLM_API_KEY", "from-process-env")
    settings = Settings(_env_file=None)
    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == "from-process-env"


def test_settings_rejects_unresolved_pass_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("LLM_API_KEY", "pass://Personal/item/LLM_API_KEY")
    with pytest.raises(ValidationError, match="Unresolved Proton Pass reference"):
        Settings(_env_file=None)


def test_get_settings_fails_when_declared_secret_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / ".env.pass"
    path.write_text("NEW_API_KEY=pass://Personal/item/NEW_API_KEY\n", encoding="utf-8")
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.delenv("NEW_API_KEY", raising=False)
    monkeypatch.setattr("app.secrets.pass_env_path", lambda root=None: path)
    clear_settings_cache()
    with pytest.raises(MissingSecretError, match="NEW_API_KEY"):
        get_settings()
    clear_settings_cache()


def test_find_pass_cli_prefers_path_then_windows_default(tmp_path: Path) -> None:
    windows = tmp_path / "pass-cli.exe"
    windows.write_text("", encoding="utf-8")
    assert find_pass_cli(path_lookup="/usr/bin/pass-cli", windows_path=windows) == Path(
        "/usr/bin/pass-cli"
    )
    assert find_pass_cli(path_lookup="", windows_path=windows) == windows
    assert find_pass_cli(path_lookup="", windows_path=tmp_path / "missing.exe") is None


def test_run_with_secrets_reports_missing_pass_cli(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / ".env.pass"
    path.write_text("NEW_API_KEY=pass://Personal/item/NEW_API_KEY\n", encoding="utf-8")
    monkeypatch.setattr("app.secrets.find_pass_cli", lambda: None)
    code = run_with_secrets(
        ["python", "-c", "print('should-not-run')"],
        env_file=path,
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "pass-cli was not found" in captured.err
    assert "should-not-run" not in captured.out


def test_resolve_child_command_substitutes_python_launchers() -> None:
    for launcher in ("python", "python3", "py", "python.exe"):
        resolved = resolve_child_command([launcher, "-m", "app"])
        assert resolved[0] == sys.executable
        assert resolved[1:] == ["-m", "app"]
    assert resolve_child_command(["pytest", "-q"]) == ["pytest", "-q"]
    explicit = str(Path("/opt/custom/python"))
    assert resolve_child_command([explicit, "-m", "app"])[0] == explicit


def test_child_environ_prepends_venv_directory(tmp_path: Path) -> None:
    venv_dir = tmp_path / "Scripts"
    venv_dir.mkdir()
    env = child_environ(environ={"PATH": "/usr/bin"}, venv_dir=venv_dir)
    assert env["PATH"].startswith(str(venv_dir))
    assert env["PATH"].endswith("/usr/bin")


def test_pass_cli_command_uses_resolved_interpreter(tmp_path: Path) -> None:
    fake_cli = tmp_path / "pass-cli"
    fake_cli.write_text("", encoding="utf-8")
    env_file = tmp_path / ".env.pass"
    env_file.write_text("NEW_API_KEY=pass://Personal/item/NEW_API_KEY\n", encoding="utf-8")
    command = build_pass_cli_command(
        fake_cli,
        resolve_child_command(["python", "-m", "app"]),
        env_file=env_file,
    )
    assert command[-3:] == [sys.executable, "-m", "app"]


def test_run_with_secrets_uses_current_interpreter_without_pass_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    def fake_run(command: list[str], check: bool, env: dict[str, str]) -> object:
        captured["command"] = command
        captured["env"] = env

        class Result:
            returncode = 0

        return Result()

    monkeypatch.setattr("app.secrets.subprocess.run", fake_run)
    code = run_with_secrets(
        ["python", "-c", "print(1)"],
        env_file=tmp_path / "missing.env.pass",
    )
    assert code == 0
    assert captured["command"] == [sys.executable, "-c", "print(1)"]


def test_run_with_secrets_reports_logged_out_session(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / ".env.pass"
    path.write_text("NEW_API_KEY=pass://Personal/item/NEW_API_KEY\n", encoding="utf-8")
    fake_cli = tmp_path / "pass-cli"
    fake_cli.write_text("", encoding="utf-8")
    code = run_with_secrets(
        ["python", "-c", "print('should-not-run')"],
        env_file=path,
        pass_cli=fake_cli,
        logged_in=False,
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "not logged in" in captured.err
    assert "should-not-run" not in captured.out
