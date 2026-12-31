import logging
import os
from fs42.slot_reader import SlotReader
from fs42.station_io import StationIO

DEFAULT_DAY_PARTS = {
    "morning": range(6, 10),
    "daytime": range(10, 18),
    "prime": range(18, 23),
    "late": [23, 0, 1, 2],
    "overnight": range(2, 6),
}


class StationConfigError(Exception):
    pass


def _schedule_error_message(e):

    if isinstance(e, KeyError):
        return f"No schedule defined for {e.args[0]}" if e.args else "Incomplete schedule"
    return str(e)


class StationManager(object):
    # the borg singleton pattern
    __we_are_all_one = {}
    _initialized = False

    __main_config_path = "confs/main_config.json"

    # public visible - be careful
    stations = []
    no_catalog = {"guide", "streaming", "web", "executable"}
    no_schedule = {"guide", "streaming", "web", "executable"}

    # NOTE: This is the borg singleton pattern - __we_are_all_one
    def __new__(cls, *args, **kwargs):
        obj = super(StationManager, cls).__new__(cls, *args, **kwargs)
        obj.__dict__ = cls.__we_are_all_one
        return obj

    def __init__(self):
        self.__dict__ = self.__we_are_all_one
        if not self._initialized:
            self._initialized = True
            if not len(self.stations):
                self.station_io = StationIO()
                self.server_conf = {
                    "channel_socket": "runtime/channel.socket",
                    "status_socket": "runtime/play_status.socket",
                    "day_parts": dict(DEFAULT_DAY_PARTS),
                    "time_format": "%H:%M",
                    "date_time_format": "%Y-%m-%dT%H:%M:%S",
                    "db_path": "runtime/fs42_fluid.db",
                    "start_mpv": True,
                    "headless": False,
                    "server_host": "0.0.0.0",
                    "server_port": 4242,
                    "title_patterns": [],
                    "title_uppercase_words": [],
                    "video_seek_timeout": 10,
                    "follow_static_symlinks": False,
                    "custom_holidays": {},
                }
                self._number_index = {}
                self._name_index = {}
                self.skipped_stations = []
                self.load_main_config()
                self.load_json_stations()
            self.guide_config = None
            for i in range(len(self.stations)):
                station = self.stations[i]
                if station["network_type"] == "guide":
                    self.guide_config = station
                    logging.getLogger().info("Loading and checking guide channel")
                    from fs42.guide_tk import GuideWindowConf

                    gconf = GuideWindowConf()
                    errors = gconf.check_config(station)
                    if len(errors):
                        logging.getLogger().error("Errors found in Guide Channel configuration:")
                        for err in errors:
                            logging.getLogger().error(err)
                        logging.getLogger().error("Please check your configuration and try agian.")
                        raise StationConfigError(
                            "Errors found in Guide Channel configuration: " + "; ".join(str(e) for e in errors)
                        )
                    else:
                        logging.getLogger().info("Guide channel checks completed.")
                elif station["network_type"] == "web":
                    #determine if the URL is to a custom guide
                    if "static/customguide/customguide.html" in station["web_url"]:
                        self.guide_config = station
                        logging.getLogger().info("Setting web channel as guide channel")

    def reload(self):
        # re-reads main_config.json and every station; settings the server was started with, like its port, need a restart
        self._initialized = False
        self.stations = []
        self.__init__()

    def local_server_url(self):
        return f"http://127.0.0.1:{self.server_conf.get('server_port', 4242)}"

    def api_key(self):
        key = self.server_conf.get("api_key")
        if isinstance(key, str) and key.strip():
            return key.strip()
        return None

    def station_by_name(self, name):
        if name in self._name_index:
            return self._name_index[name]
        return None

    def station_by_channel(self, channel_number):
        if channel_number in self._number_index:
            return self._number_index[channel_number]
        return None

    def index_from_channel(self, channel):
        index = 0
        for station in self.stations:
            if station["channel_number"] == channel:
                return index
            index += 1
        return None

    def get_day_parts(self):
        return self.server_conf["day_parts"]

    def get_custom_holidays(self):
        return self.server_conf["custom_holidays"]

    def _validate_custom_holiday_names(self):
        # imported here rather than at module scope - schedule_hint imports
        # station_manager, so a top level import would be circular
        from fs42 import schedule_hint

        schedule_hint.validate_custom_holiday_names(
            self.server_conf.get("custom_holidays", {}), self.server_conf["day_parts"].keys()
        )

    def load_main_config(self):
        _l = logging.getLogger("STATIONMANAGER")
        d = self.station_io.load_main_config()

        if d is not None:
            try:
                to_check = [
                    "channel_socket",
                    "status_socket",
                    "time_format",
                    "start_mpv",
                    "headless",
                    "db_path",
                    "server_host",
                    "server_port",
                    "normalize_titles",
                    "tmdb_api_key",
                    "recall_last_channel",
                    "schedule_agent",
                    "video_seek_timeout",
                    "overlay_conf",
                    "start_channel",
                    "follow_static_symlinks",
                    "parental_controls_pin",
                    "parental_controls_theme",
                    "custom_holidays",
                    "api_key",
                    "standby_image",
                    "preemptions",
                ]

                for unknown in self.station_io.unknown_main_config_keys(d):
                    hint = f" (did you mean '{unknown['suggestion']}'?)" if unknown["suggestion"] else ""
                    _l.warning(f"main_config.json: unknown setting '{unknown['key']}'{hint}")

                for key in to_check:
                    if key in d:
                        self.server_conf[key] = d[key]

                # Load custom title patterns if provided
                if "title_patterns" in d:
                    import re
                    custom_patterns = []
                    for i, pattern_config in enumerate(d["title_patterns"]):
                        try:
                            # Validate that required fields exist
                            if "pattern" not in pattern_config:
                                _l.error(f"title_patterns[{i}]: missing 'pattern' field")
                                continue
                            if "group" not in pattern_config:
                                _l.error(f"title_patterns[{i}]: missing 'group' field")
                                continue

                            # Validate that the regex compiles
                            re.compile(pattern_config["pattern"])

                            # Add as tuple (pattern, group) to match existing format
                            custom_patterns.append((pattern_config["pattern"], pattern_config["group"]))

                            desc = pattern_config.get("description", f"Custom pattern {i+1}")
                            _l.info(f"Loaded custom title pattern: {desc}")
                        except re.error as e:
                            _l.error(f"Invalid regex in title_patterns[{i}]: {e}")
                            _l.error(f"Pattern was: {pattern_config.get('pattern', 'N/A')}")

                    self.server_conf["title_patterns"] = custom_patterns
                    if custom_patterns:
                        _l.info(f"Loaded {len(custom_patterns)} custom title pattern(s)")

                if "title_uppercase_words" in d:
                    words = d["title_uppercase_words"]
                    if isinstance(words, list) and all(isinstance(w, str) for w in words):
                        self.server_conf["title_uppercase_words"] = words
                    else:
                        _l.error("title_uppercase_words must be a list of words - ignoring it")

                if "day_parts" in d:
                    new_parts = {}
                    for key in d["day_parts"]:
                        start_hour = d["day_parts"][key]["start_hour"]
                        end_hour = d["day_parts"][key]["end_hour"]
                        if end_hour > start_hour:
                            new_parts[key] = range(start_hour, end_hour)
                        else:
                            # wraps midnight - manually build the list of hours
                            hours = []
                            hour = start_hour
                            while hour <= 23:
                                hours.append(hour)
                                hour += 1
                            hour = 0
                            while hour <= end_hour:
                                hours.append(hour)
                                hour += 1
                            new_parts[key] = hours
                    self.server_conf["day_parts"] = new_parts

                # has to run after day_parts is final, since a holiday can collide
                # with a custom day part name just as easily as a built-in one
                self._validate_custom_holiday_names()



                if "date_time_format" not in d:
                    # check the environment variable or set default then
                    self.server_conf["date_time_format"] = os.environ.get("FS42_TS", "%Y-%m-%dT%H:%M:%S")
                else:
                    self.server_conf["date_time_format"] = d["date_time_format"]

            except Exception as e:
                print(e)
                _l.exception(e)
                _l.error(f"Error loading main config overrides from {self.station_io.main_config_path}")
                raise StationConfigError(
                    f"Error loading main config overrides from {self.station_io.main_config_path}: {e}"
                ) from e
        # else: skip, no overrides (title_patterns already initialized to [] in __init__)

    def load_json_stations(self):
        _l = logging.getLogger("STATIONMANAGER")

        try:
            # Let StationIO do all the heavy lifting
            station_configs, skipped = self.station_io.load_and_process_all_stations()
        except Exception as e:
            _l.error("*" * 60)
            _l.error("Error loading station configurations")
            _l.exception(e)
            _l.error("*" * 60)
            raise StationConfigError(f"Error loading station configurations: {e}") from e

        loaded = []
        for station in station_configs:
            if station["network_type"] == "standard":
                try:
                    station = SlotReader.smooth_tags(station)
                except Exception as e:
                    network_name = station.get("network_name")
                    _l.error("*" * 60)
                    _l.error(f"Skipping station with unusable schedule: {network_name}")
                    _l.error(f"Station will not be live until this is fixed: {e}")
                    _l.error("*" * 60)
                    skipped.append({
                        "filename": self.station_io.find_config_by_network_name(network_name),
                        "network_name": network_name,
                        "error": _schedule_error_message(e),
                    })
                    continue
            loaded.append(station)

        self.stations = sorted(loaded, key=lambda station: station["channel_number"])
        self.skipped_stations = skipped
        self._build_indexes()

        if skipped:
            _l.warning(f"{len(skipped)} station config(s) skipped and not live:")
            for entry in skipped:
                _l.warning(f"  {entry['filename']}: {entry['error']}")

    def _build_indexes(self):
        """Build name and channel number indexes for fast lookup."""
        _l = logging.getLogger("STATIONMANAGER")
        self._name_index = {}
        self._number_index = {}
        for station in self.stations:
            name = station["network_name"]
            number = station["channel_number"]
            if name in self._name_index:
                _l.warning(f"Duplicate network_name '{name}' - only one will be reachable by name")
            if number in self._number_index:
                _l.warning(f"Duplicate channel_number {number} - only one will be reachable by channel")
            self._name_index[name] = station
            self._number_index[number] = station

    def write_station_config(self, network_name, config_data, is_update=False):

        # Let StationIO handle validation, uniqueness checks, and file writing
        success, message, file_path = self.station_io.save_station_config(
            network_name, config_data, is_update
        )

        if success:
            # Reload the station configuration
            self._reload_stations()

        return success, message, file_path

    def delete_station_config(self, network_name):

        # Let StationIO handle existence checks and file deletion
        success, message = self.station_io.remove_station_config(network_name)

        if success:
            # Reload stations
            self._reload_stations()

        return success, message

    def _reload_stations(self):

        _l = logging.getLogger("STATIONMANAGER")
        _l.info("Reloading station configurations...")

        # Reload from disk - smooths tags and rebuilds indexes
        self.load_json_stations()

        _l.info(f"Reloaded {len(self.stations)} station(s)")
