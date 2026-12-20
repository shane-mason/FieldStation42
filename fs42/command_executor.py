import logging
import subprocess
import shlex
import time

from fs42.station_manager import StationManager
from fs42.station_player import PlayerOutcome, PlayerState, StationPlayer, update_status_socket

logger = logging.getLogger("CommandExecutor")


class CommandExecutor:
    def __init__(self, command_str):
        self.command = command_str
        self.process = None

    def start(self):
        try:
            # Safely split command with spaces/quotes
            args = shlex.split(self.command)
            self.process = subprocess.Popen(args)
        except Exception as e:
            raise RuntimeError(f"Failed to start command: {e}")

    def stop(self):
        if self.process:
            self.process.terminate()
            self.process.wait()
            self.process = None

    def get_status(self):
        if self.process is None:
            return "stopped"
        elif self.process.poll() is not None:
            return "completed"
        else:
            return "running"


def shutdown_executable(channel_conf, process):
    if "executable_shutdown" in channel_conf:
        try:
            CommandExecutor(channel_conf["executable_shutdown"]).start()
            return
        except RuntimeError as e:
            logger.error(f"Shutdown command failed, terminating the app instead: {e}")
    process.stop()


def execute_command(channel_conf, input_check_fn):
    network_name = channel_conf["network_name"]
    process = CommandExecutor(channel_conf["executable_command"])
    try:
        process.start()
    except RuntimeError as e:
        logger.error(f"Could not start the app for {network_name}: {e}")
        return PlayerOutcome(PlayerState.FAILED)

    update_status_socket(
        "playing",
        network_name,
        channel_conf["channel_number"],
        network_name,
        timestamp=StationManager().server_conf["date_time_format"],
        content_type="executable",
    )

    exit_logged = False
    while True:
        time.sleep(0.05)
        response = input_check_fn()
        if response and not StationPlayer.is_non_interrupting(response):
            logger.info(f"Leaving {network_name}, shutting down the app")
            shutdown_executable(channel_conf, process)
            return response

        if not exit_logged and process.get_status() != "running":
            logger.info(f"The app for {network_name} exited, waiting for a channel change")
            exit_logged = True
