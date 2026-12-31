import datetime
import importlib.util
import logging
import os
import re

DEFAULT_BUMP_SECONDS = 7
# too little left to be worth joining, and seeking this close to the end of a file is unreliable
MIN_REMAINING_SECONDS = 2
# switching over takes a moment - don't clip the opening of a video that is starting on time
ON_TIME_SECONDS = 3


YEARLY_PATTERN = re.compile(r"^\d{2}-\d{2}T")


def parse_when(value):
    """Returns (when, yearly). Without a year, like 12-31T23:50:00, it repeats every year."""
    if YEARLY_PATTERN.match(value):
        # any leap year will do - it lets February 29 through
        when = datetime.datetime.fromisoformat(f"2000-{value}")
        if when.tzinfo is not None:
            raise ValueError("a yearly date can't have a time zone")
        return when, True

    when = datetime.datetime.fromisoformat(value)
    if when.tzinfo is not None:
        when = when.astimezone().replace(tzinfo=None)
    return when, False


def bumps_available(headless, server_running):
    if headless or not server_running:
        return False
    try:
        return importlib.util.find_spec("PySide6.QtWebEngineWidgets") is not None
    except ModuleNotFoundError:
        return False


def _probe_duration(path):
    # imported here because it is slow to load and most setups have no preemptions
    from fs42.media_processor import MediaProcessor

    duration, hint = MediaProcessor._get_duration(path)
    if duration <= 0:
        raise ValueError(f"could not read the length of {path}" + (f": {hint}" if hint else ""))
    return duration


class Preemption:
    def __init__(self, conf, show_bump=True):
        self.video = conf["video"]
        self.when, self.yearly = parse_when(conf["when"])
        self.channels = conf.get("channels", "all")
        if self.channels != "all" and not isinstance(self.channels, list):
            raise ValueError('channels must be "all" or a list of channel numbers')
        if not os.path.isfile(self.video):
            raise ValueError(f"file not found: {self.video}")

        self.bump = None
        self.bump_length = datetime.timedelta(0)
        if show_bump and conf.get("autobump"):
            self.bump = dict(conf["autobump"])
            if "title" not in self.bump:
                raise ValueError("autobump needs a title")
            bump_seconds = self.bump.get("duration") or DEFAULT_BUMP_SECONDS
            self.bump_length = datetime.timedelta(seconds=bump_seconds)

        self.length = self.bump_length + datetime.timedelta(seconds=_probe_duration(self.video))
        self._finished_start = None

    def start(self, now):
        """The most recent start. Looking back means one that began before midnight on December 31 is still found."""
        if not self.yearly:
            return self.when
        # February 29 can be up to 8 years back
        for year in range(now.year, now.year - 9, -1):
            try:
                start = self.when.replace(year=year)
            except ValueError:
                continue
            if start <= now:
                return start
        return None

    def video_start(self, now):
        return self.start(now) + self.bump_length

    def finish(self, now):
        self._finished_start = self.start(now)

    def is_over(self, now):
        return not self.yearly and self.when + self.length <= now

    def covers(self, station_config):
        if self.channels == "all":
            # preempting an executable channel shuts its app down, so it has to be asked for
            return station_config["network_type"] != "executable"
        return station_config["channel_number"] in self.channels

    def is_active(self, now):
        start = self.start(now)
        if start is None or start == self._finished_start:
            return False
        return start <= now < start + self.length - datetime.timedelta(seconds=MIN_REMAINING_SECONDS)

    def bump_remaining(self, now):
        if not self.bump:
            return 0
        return max(0, (self.video_start(now) - now).total_seconds())

    def video_offset(self, now):
        offset = (now - self.video_start(now)).total_seconds()
        return offset if offset > ON_TIME_SECONDS else 0


class PreemptionSchedule:
    def __init__(self, confs, show_bumps=True, now=None):
        self._l = logging.getLogger("Preemption")
        self.preemptions = []
        now = now or datetime.datetime.now()

        if not isinstance(confs, list):
            self._l.error("preemptions must be a list - ignoring it")
            return

        for i, conf in enumerate(confs):
            try:
                preemption = Preemption(conf, show_bumps)
            except Exception as e:
                self._l.error(f"Ignoring preemptions[{i}]: {type(e).__name__}: {e}")
                continue
            if preemption.is_over(now):
                self._l.info(f"Preemption {preemption.video} at {conf['when']} is already over")
                continue
            self._l.info(f"Preemption {preemption.video} runs {'every year ' if preemption.yearly else ''}at {conf['when']} for {preemption.length}")
            if conf.get("autobump") and not preemption.bump:
                self._l.warning(f"Skipping the autobump for {preemption.video} - it needs a display, PySide6 and the web server")
            self.preemptions.append(preemption)

    def active_for(self, station_config, now=None):
        now = now or datetime.datetime.now()
        for preemption in self.preemptions:
            if preemption.is_active(now) and preemption.covers(station_config):
                return preemption
        return None
