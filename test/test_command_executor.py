import shlex
from types import SimpleNamespace

import pytest

import fs42.command_executor as command_executor
from fs42.station_player import PlayerOutcome, PlayerState

CHANNEL_CHANGE = PlayerOutcome(PlayerState.CHANNEL_CHANGE, '{"command": "up"}')


@pytest.fixture
def statuses(monkeypatch):
    written = []
    monkeypatch.setattr(
        command_executor, "update_status_socket", lambda *args, **kwargs: written.append((args, kwargs))
    )
    monkeypatch.setattr(
        command_executor, "StationManager", lambda: SimpleNamespace(server_conf={"date_time_format": "%Y"})
    )
    return written


@pytest.fixture
def started(monkeypatch, statuses):
    processes = []
    real_popen = command_executor.subprocess.Popen

    def popen(args):
        process = real_popen(args)
        processes.append(process)
        return process

    monkeypatch.setattr(command_executor.subprocess, "Popen", popen)
    yield processes
    for process in processes:
        if process.poll() is None:
            process.kill()
        process.wait()


def _conf(command="sleep 30", **extra):
    return {"network_name": "App", "channel_number": 5, "executable_command": command, **extra}


@pytest.mark.parametrize("payload", ["web_key:Enter", "mpv_command:cycle_audio", "parental_digit:1", "parental_clear"])
def test_non_interrupting_input_keeps_the_app_running(started, payload):
    running_after_key = []

    def inputs():
        yield PlayerOutcome(PlayerState.SUCCESS, payload)
        running_after_key.append(started[0].poll() is None)
        yield CHANNEL_CHANGE

    script = inputs()
    outcome = command_executor.execute_command(_conf(), lambda: next(script))

    assert outcome is CHANNEL_CHANGE
    assert running_after_key == [True]
    assert len(started) == 1
    assert started[0].poll() is not None


def test_app_exiting_waits_for_channel_change(started):
    def inputs():
        started[0].wait(timeout=5)
        yield None
        yield None
        yield CHANNEL_CHANGE

    script = inputs()
    outcome = command_executor.execute_command(_conf("true"), lambda: next(script))

    assert outcome is CHANNEL_CHANGE
    assert len(started) == 1


def test_missing_command_fails_without_raising(statuses):
    outcome = command_executor.execute_command(_conf("fs42-no-such-command"), lambda: None)
    assert outcome.status == PlayerState.FAILED
    assert statuses == []


def test_shutdown_command_replaces_terminate(started, tmp_path):
    marker = tmp_path / "shutdown"
    conf = _conf(executable_shutdown=f"touch {shlex.quote(str(marker))}")
    command_executor.execute_command(conf, lambda: CHANNEL_CHANGE)

    started[1].wait(timeout=5)
    assert marker.exists()
    assert started[0].poll() is None


def test_broken_shutdown_command_terminates_the_app(started):
    conf = _conf(executable_shutdown="fs42-no-such-command")
    outcome = command_executor.execute_command(conf, lambda: CHANNEL_CHANGE)

    assert outcome is CHANNEL_CHANGE
    assert started[0].poll() is not None


def test_status_reports_the_executable_channel(started, statuses):
    command_executor.execute_command(_conf(), lambda: CHANNEL_CHANGE)

    assert len(statuses) == 1
    args, kwargs = statuses[0]
    assert args[:3] == ("playing", "App", 5)
    assert kwargs["content_type"] == "executable"
