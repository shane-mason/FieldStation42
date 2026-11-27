import asyncio
import json
import os
import subprocess
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from fs42.fs42_server import auth
from fs42.fs42_server.api import manage

KEY = "correct-horse-battery-staple"


def _request(headers=None, cookies=None):
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    if cookies:
        raw.append((b"cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()).encode()))
    return Request({
        "type": "http",
        "method": "POST",
        "path": "/manage/restart",
        "query_string": b"",
        "headers": raw,
        "client": ("10.0.0.5", 50000),
    })


@pytest.fixture
def key_on():
    manager = MagicMock()
    manager.return_value.api_key.return_value = KEY
    with patch("fs42.fs42_server.auth.StationManager", manager), \
            patch("fs42.fs42_server.api.manage.StationManager", manager):
        yield


@pytest.fixture
def key_off():
    manager = MagicMock()
    manager.return_value.api_key.return_value = None
    with patch("fs42.fs42_server.auth.StationManager", manager), \
            patch("fs42.fs42_server.api.manage.StationManager", manager):
        yield


def test_require_admin_refuses_when_no_key(key_off):
    with pytest.raises(HTTPException) as e:
        auth.require_admin(_request(headers={"X-API-Key": KEY}))
    assert e.value.status_code == 403


def test_require_admin_rejects_wrong_key(key_on):
    with pytest.raises(HTTPException) as e:
        auth.require_admin(_request(headers={"X-API-Key": "wrong"}))
    assert e.value.status_code == 401


def test_require_admin_accepts_key_and_session(key_on):
    auth.require_admin(_request(headers={"X-API-Key": KEY}))
    auth.require_admin(_request(cookies={auth.SESSION_COOKIE: auth.session_token(KEY)}))


def test_status_with_key_off(key_off):
    assert manage.status() == {"enabled": False, "started_at": manage.STARTED_AT}


def test_status_shape(key_on, monkeypatch):
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    status = manage.status()
    assert status["enabled"] is True
    assert status["systemd"] is False
    assert status["units"] == []
    assert status["standby"] is False and status["standby_available"] is False
    assert "is_repo" in status["git"]
    assert status["started_at"] == manage.STARTED_AT


def test_restart_needs_systemd(monkeypatch):
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    with pytest.raises(HTTPException) as e:
        manage.restart(_request())
    assert e.value.status_code == 409


def test_restart_hands_off_to_systemd_run(monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "abc")
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        if argv[:2] == ["systemctl", "--user"]:
            return subprocess.CompletedProcess(argv, 0,
                "fs42.service loaded active running FS42\n"
                "fs42-osd.service loaded active running OSD\n", "")
        return subprocess.CompletedProcess(argv, 0, "", "")

    with patch("fs42.fs42_server.api.manage.subprocess.run", fake_run):
        result = manage.restart(_request())

    assert result["units"] == ["fs42.service", "fs42-osd.service"]
    handoff = calls[-1]
    assert handoff[0] == "systemd-run"
    assert handoff[-3:] == ["restart", "fs42.service", "fs42-osd.service"]


def test_stop_without_systemd_uses_player_queue(monkeypatch):
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    monkeypatch.delenv("FS42_STANDBY", raising=False)
    queue = MagicMock()
    request = _request()
    request.scope["app"] = MagicMock()
    request.app.state.player_command_queue = queue
    manage.stop(request)
    queue.put.assert_called_once_with({"command": "exit"})


def _fake_systemctl(active="", enabled="", standby_installed=True):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        out = ""
        if "list-units" in argv:
            out = active
        elif "list-unit-files" in argv and manage.STANDBY_UNIT in argv:
            out = f"{manage.STANDBY_UNIT} static -\n" if standby_installed else ""
        elif "list-unit-files" in argv:
            out = enabled
        return subprocess.CompletedProcess(argv, 0, out, "")

    return calls, fake_run


ACTIVE = ("fs42.service loaded active running FS42\nfs42-osd.service loaded active running OSD\n"
          "fs42-remote-controller.service loaded active running Remote\n")


def test_stop_goes_to_standby_when_installed(monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "abc")
    monkeypatch.delenv("FS42_STANDBY", raising=False)
    calls, fake_run = _fake_systemctl(active=ACTIVE)
    with patch("fs42.fs42_server.api.manage.subprocess.run", fake_run):
        result = manage.stop(_request())
    assert result["status"] == "standby"
    assert calls[-1][0] == "systemd-run" and calls[-1][-2:] == ["start", manage.STANDBY_UNIT]


def test_stop_without_standby_stops_units(monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "abc")
    monkeypatch.delenv("FS42_STANDBY", raising=False)
    calls, fake_run = _fake_systemctl(active=ACTIVE, standby_installed=False)
    with patch("fs42.fs42_server.api.manage.subprocess.run", fake_run):
        result = manage.stop(_request())
    assert result["status"] == "stopping"
    assert calls[-1][-3:] == ["stop", "fs42.service", "fs42-osd.service"]
    assert manage.REMOTE_UNIT not in calls[-1]


def test_stop_in_standby_is_refused(monkeypatch):
    monkeypatch.setenv("FS42_STANDBY", "1")
    with pytest.raises(HTTPException) as e:
        manage.stop(_request())
    assert e.value.status_code == 409


def test_start_brings_up_enabled_units_like_boot(monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "abc")
    monkeypatch.setenv("FS42_STANDBY", "1")
    enabled = "fs42.service enabled enabled\nfs42-remote-controller.service enabled enabled\n"
    calls, fake_run = _fake_systemctl(enabled=enabled)
    with patch("fs42.fs42_server.api.manage.subprocess.run", fake_run):
        result = manage.start(_request())
    assert result["units"] == ["fs42.service", "fs42-remote-controller.service"]
    assert calls[-1][0] == "systemd-run" and calls[-1][-3:] == ["start", "fs42.service", "fs42-remote-controller.service"]


def test_start_falls_back_to_main_service(monkeypatch):
    monkeypatch.setenv("FS42_STANDBY", "1")
    calls, fake_run = _fake_systemctl()
    with patch("fs42.fs42_server.api.manage.subprocess.run", fake_run):
        assert manage.start(_request())["units"] == ["fs42.service"]


def test_start_when_running_is_refused(monkeypatch):
    monkeypatch.delenv("FS42_STANDBY", raising=False)
    with pytest.raises(HTTPException) as e:
        manage.start(_request())
    assert e.value.status_code == 409


def test_standby_unit_stops_every_fs42_unit_but_the_remote():
    import glob
    template = os.path.join(manage.PROJECT_ROOT, "install", "systemd", "fs42-standby.service.template")
    text = open(template).read()
    assert "[Install]" not in text
    units = [os.path.basename(t)[:-len(".template")]
             for t in glob.glob(os.path.join(manage.PROJECT_ROOT, "install", "systemd", "*.service.template"))]
    conflicts = next(line for line in text.splitlines() if line.startswith("Conflicts="))
    # the remote stays up so its power button can start FieldStation42 again
    assert manage.REMOTE_UNIT not in conflicts
    for unit in units:
        if unit not in (manage.STANDBY_UNIT, manage.REMOTE_UNIT):
            assert unit in conflicts


# --- git, against real throwaway repos ---

def _sh(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def _commit(cwd, name, text, message):
    with open(os.path.join(cwd, name), "w") as f:
        f.write(text)
    _sh(cwd, "add", name)
    _sh(cwd, "commit", "-q", "-m", message)


@pytest.fixture
def repos(tmp_path, monkeypatch):
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GIT_AUTHOR_NAME", "t")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "t@example.invalid")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@example.invalid")
    origin = tmp_path / "origin.git"
    upstream = tmp_path / "upstream"
    install = tmp_path / "install"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(upstream)], check=True)
    _sh(upstream, "checkout", "-q", "-b", "main")
    _commit(upstream, "app.py", "v1\n", "first")
    _commit(upstream, "requirements.txt", "fastapi\n", "deps")
    _sh(upstream, "push", "-q", "-u", "origin", "main")
    subprocess.run(["git", "clone", "-q", str(origin), str(install)], check=True)
    monkeypatch.setattr(manage, "PROJECT_ROOT", str(install))
    monkeypatch.setattr(manage, "_in_docker", lambda: False)
    return upstream, install


def _push_change(upstream, name="app.py", text="v2\n", message="second"):
    _commit(upstream, name, text, message)
    _sh(upstream, "push", "-q")


def _body(response):
    return response.status_code, json.loads(response.body)


def test_status_reports_branch_and_upstream(repos):
    git = manage._git_status()
    assert git["is_repo"] and git["branch"] == "main" and git["upstream"] == "origin/main"
    assert git["subject"] == "deps" and git["dirty"] is False


def test_check_reports_incoming(repos):
    upstream, _ = repos
    _push_change(upstream)
    check = manage.update_check()
    assert check["behind"] == 1 and check["ahead"] == 0
    assert check["incoming"][0]["subject"] == "second"


def test_update_fast_forwards(repos):
    upstream, install = repos
    _push_change(upstream, "requirements.txt", "fastapi\nuvicorn\n", "more deps")
    result = manage.update(_request())
    assert result["status"] == "updated"
    assert result["requirements_changed"] is True
    assert (install / "requirements.txt").read_text() == "fastapi\nuvicorn\n"


def test_update_when_current(repos):
    assert manage.update(_request())["status"] == "current"


def test_update_refuses_to_touch_local_edits(repos):
    upstream, install = repos
    _push_change(upstream)
    (install / "app.py").write_text("my edit\n")
    status, body = _body(manage.update(_request()))
    assert status == 409 and body["reason"] == "local edits"
    assert (install / "app.py").read_text() == "my edit\n"


def test_update_reports_diverged(repos):
    upstream, install = repos
    _push_change(upstream)
    _commit(install, "local.txt", "x\n", "local work")
    status, body = _body(manage.update(_request()))
    assert status == 409 and body["reason"] == "diverged"


def test_no_upstream_is_blocked(repos):
    _, install = repos
    _sh(install, "checkout", "-q", "-b", "feature")
    assert manage._update_blocker(manage._git_status())
    with pytest.raises(HTTPException) as e:
        manage.update(_request())
    assert e.value.status_code == 409


def test_not_a_repo(tmp_path, monkeypatch):
    monkeypatch.setattr(manage, "PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    assert manage._git_status() == {"is_repo": False}


def _config_request(body):
    async def json():
        return body
    return SimpleNamespace(client=SimpleNamespace(host="10.0.0.5"), json=json)


@pytest.fixture
def config_dir(tmp_path, monkeypatch, key_on):
    monkeypatch.setattr(manage, "PROJECT_ROOT", str(tmp_path))
    (tmp_path / "confs").mkdir()
    path = tmp_path / "confs" / "main_config.json"
    path.write_text(json.dumps({"api_key": KEY, "start_chanel": 3}))
    return path


def _route(path, method):
    return next(r for r in manage.router.routes if r.path == path and method in r.methods)


@pytest.mark.parametrize("method", ["GET", "PUT"])
def test_config_routes_require_admin(method):
    deps = [d.call for d in _route("/manage/config", method).dependant.dependencies]
    assert auth.require_admin in deps


def test_get_config_lists_unknown_keys(config_dir):
    result = manage.get_config()
    assert result["config"] == {"api_key": KEY, "start_chanel": 3}
    assert result["unknown"] == [{"key": "start_chanel", "suggestion": "start_channel"}]
    assert "start_channel" in result["schema"]["properties"]


def test_put_config_rejects_invalid_and_leaves_file(config_dir, monkeypatch):
    before = config_dir.read_text()
    handoff = MagicMock()
    monkeypatch.setattr(manage, "_handoff", handoff)
    with pytest.raises(HTTPException) as e:
        asyncio.run(manage.put_config(_config_request({"config": {"api_key": KEY, "server_port": 0}})))
    assert e.value.status_code == 400
    assert "server_port" in e.value.detail
    assert config_dir.read_text() == before
    handoff.assert_not_called()


def test_put_config_refuses_to_drop_the_key(config_dir):
    with pytest.raises(HTTPException) as e:
        asyncio.run(manage.put_config(_config_request({"config": {"start_channel": 3}})))
    assert e.value.status_code == 400


def test_put_config_writes_backs_up_and_restarts(config_dir, monkeypatch):
    before = config_dir.read_text()
    monkeypatch.setenv("INVOCATION_ID", "abc")
    monkeypatch.setattr(manage, "_active_units", lambda: ["fs42.service"])
    handoff = MagicMock()
    monkeypatch.setattr(manage, "_handoff", handoff)
    conf = {"api_key": KEY, "start_chanel": 3, "start_channel": 5}

    result = asyncio.run(manage.put_config(_config_request({"config": conf})))

    assert json.loads(result.body) == {"status": "restarting", "units": ["fs42.service"]}
    assert json.loads(config_dir.read_text()) == conf
    assert (config_dir.parent / "main_config.json.bak").read_text() == before
    handoff.assert_called_once_with("restart", ["fs42.service"])
    assert "set-cookie" not in result.headers


def test_put_config_without_systemd_reloads(config_dir, monkeypatch):
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    handoff = MagicMock()
    monkeypatch.setattr(manage, "_handoff", handoff)

    result = asyncio.run(manage.put_config(_config_request({"config": {"api_key": "a-brand-new-key"}})))

    assert json.loads(result.body) == {"status": "reloaded"}
    assert json.loads(config_dir.read_text()) == {"api_key": "a-brand-new-key"}
    manage.StationManager.return_value.reload.assert_called_once()
    assert auth.session_token("a-brand-new-key") in result.headers["set-cookie"]
    handoff.assert_not_called()


def test_put_config_reload_failure_reports_it(config_dir, monkeypatch):
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    manage.StationManager.return_value.reload.side_effect = RuntimeError("bad station")

    result = asyncio.run(manage.put_config(_config_request({"config": {"api_key": KEY}})))

    assert result["status"] == "saved" and "bad station" in result["reason"]
    assert json.loads(config_dir.read_text()) == {"api_key": KEY}


def test_put_config_key_change_sets_new_cookie(config_dir, monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "abc")
    monkeypatch.setattr(manage, "_active_units", lambda: ["fs42.service"])
    monkeypatch.setattr(manage, "_handoff", MagicMock())

    result = asyncio.run(manage.put_config(_config_request({"config": {"api_key": "a-brand-new-key"}})))

    assert auth.session_token("a-brand-new-key") in result.headers["set-cookie"]
