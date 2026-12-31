import json
import logging
import os
import glob
import re
import shutil
import datetime
from pathlib import Path

from fs42.config_processor import ConfigProcessor
from fs42 import schedule_hint
from fs42 import timings


MAIN_CONFIG_SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main_config_schema.json")

MAIN_CONFIG_PATTERN_MESSAGES = {
    "api_key": "can't be blank",
    "parental_controls_pin": "must be exactly four digits",
}


class StationIO:
    """
    StationIO handles all file I/O operations for station configurations.
    This includes reading, writing, and deleting station configuration files.
    """

    # Defaults for optional station config fields
    OVERWATCH_DEFAULTS = {
        "network_type": "standard",
        "schedule_increment": 30,
        "break_strategy": "standard",
        "commercial_free": False,
        "clip_shows": [],
        "break_duration": 120,
        "hidden": False,
        "media_filter": "video",
    }

    # Fields that reference files that should exist
    FILE_CHECKS = ["content_dir", "sign_off_video", "off_air_video", "standby_image", "be_right_back_media"]

    # Network types that don't have catalogs or schedules
    NO_CATALOG = {"guide", "streaming", "web", "executable"}
    NO_SCHEDULE = {"guide", "streaming", "web", "executable"}

    def __init__(self):
        self._l = logging.getLogger("STATIONIO")
        self.confs_dir = "confs/"
        self.main_config_path = "confs/main_config.json"
        self.schema_path = "fs42/station_config_schema.json"

    def load_schema(self):
        if os.path.exists(self.schema_path):
            with open(self.schema_path) as f:
                return json.load(f)
        return None

    def normalize_filename(self, network_name):
        # Convert to lowercase, replace spaces and special chars with underscores
        safe_name = re.sub(r'[^\w\s-]', '', network_name.lower())
        safe_name = re.sub(r'[-\s]+', '_', safe_name)
        return safe_name.strip('_')

    def get_config_file_path(self, network_name):
        filename = self.normalize_filename(network_name)
        return f"{self.confs_dir}{filename}.json"

    def load_main_config(self):

        if os.path.exists(self.main_config_path):
            try:
                with open(self.main_config_path) as f:
                    return json.load(f)
            except Exception as e:
                self._l.error(f"Error loading main config from {self.main_config_path}")
                self._l.exception(e)
                raise
        return None

    def load_all_station_configs(self):

        cfiles = glob.glob(f"{self.confs_dir}*.json")
        station_configs = []

        for fname in cfiles:
            # Skip the main config file
            if os.path.normpath(fname) != os.path.normpath(self.main_config_path):
                try:
                    with open(fname) as f:
                        d = json.load(f)
                        station_configs.append({
                            'config': d,
                            'filename': fname
                        })
                except Exception as e:
                    self._l.error(f"Error loading station configuration: {fname}")
                    self._l.exception(e)
                    raise

        return station_configs

    def read_raw_station_config(self, network_name):

        file_path = self.find_config_by_network_name(network_name)

        if file_path is None:
            return False, None, f"Station '{network_name}' not found"

        try:
            with open(file_path) as f:
                raw_data = json.load(f)
            return True, raw_data, None
        except Exception as e:
            self._l.error(f"Error reading configuration file: {file_path}")
            self._l.exception(e)
            return False, None, f"Failed to read configuration: {str(e)}"

    def list_raw_station_configs(self):

        cfiles = glob.glob(f"{self.confs_dir}*.json")
        raw_configs = []

        for fname in cfiles:
            # Skip the main config file
            if os.path.normpath(fname) != os.path.normpath(self.main_config_path):
                try:
                    with open(fname) as f:
                        raw_data = json.load(f)
                        raw_configs.append(raw_data)
                except Exception as e:
                    self._l.error(f"Error loading station configuration: {fname}")
                    self._l.exception(e)
                    # Continue loading other stations even if one fails
                    continue

        return raw_configs

    def write_station_config(self, file_path, config_data):

        # Create backup if file exists
        if os.path.exists(file_path):
            backup_path = f"{file_path}.bak"
            try:
                shutil.copy2(file_path, backup_path)
                self._l.info(f"Created backup: {backup_path}")
            except Exception as e:
                self._l.error(f"Failed to create backup: {e}")
                return False, f"Failed to create backup: {str(e)}"

        # Write to temporary file first (atomic write)
        temp_path = f"{file_path}.tmp"
        try:
            with open(temp_path, 'w') as f:
                json.dump(config_data, f, indent=2)

            # Rename temp file to actual file (atomic on POSIX systems)
            os.rename(temp_path, file_path)
            self._l.info(f"Successfully wrote configuration to {file_path}")

            return True, "Configuration file written successfully"

        except Exception as e:
            self._l.error(f"Failed to write configuration: {e}")
            # Clean up temp file if it exists
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError as cleanup_error:
                    self._l.warning(f"Failed to clean up temp file {temp_path}: {cleanup_error}")
            return False, f"Failed to write configuration: {str(e)}"

    def delete_station_file(self, file_path):

        if not os.path.exists(file_path):
            return False, f"Configuration file not found: {file_path}"

        # Create backup before deletion
        backup_path = f"{file_path}.bak"
        try:
            shutil.copy2(file_path, backup_path)
            self._l.info(f"Created backup before deletion: {backup_path}")
        except Exception as e:
            self._l.warning(f"Failed to create backup: {e}")

        # Delete the file
        try:
            os.remove(file_path)
            self._l.info(f"Deleted configuration file: {file_path}")
            return True, "Configuration file deleted successfully"
        except Exception as e:
            self._l.error(f"Failed to delete configuration: {e}")
            return False, f"Failed to delete configuration: {str(e)}"

    def find_config_by_network_name(self, network_name):

        for conf_file in glob.glob(f"{self.confs_dir}*.json"):
            if os.path.normpath(conf_file) != os.path.normpath(self.main_config_path):
                try:
                    with open(conf_file) as f:
                        d = json.load(f)
                        if d.get("station_conf", {}).get("network_name") == network_name:
                            self._l.info(f"Found configuration for '{network_name}' in: {conf_file}")
                            return conf_file
                except (OSError, json.JSONDecodeError, KeyError) as e:
                    # Skip files that can't be read, parsed, or don't have expected structure
                    self._l.debug(f"Skipping {conf_file} during search: {e}")
                    continue
        return None

    def _process_single_config(self, config_data, filename):

        # Preprocess the configuration
        config_data["station_conf"] = ConfigProcessor.preprocess(config_data["station_conf"])

        station_conf = config_data["station_conf"]

        # first thing, check if there are availability rules:
        active_rules = station_conf.get("active_rules", None)
        if active_rules:
            if "date_range" in active_rules:
                # then, use scheduling hints and see this station should be available
                parses = schedule_hint.RangeHint.test_pattern(active_rules["date_range"])
                if parses:
                    hint = schedule_hint.RangeHint(active_rules["date_range"])
                    if not hint.hint(datetime.datetime.now()):
                        # then, the active rule doesn't match, so this station isn't active
                        self._l.info(f"Skipping {filename} since marked inactive")
                        return None
                else:
                    self._l.warning(f"Active rule date_range doesn't parse as a range {active_rules['date_range']}")
            else:
                self._l.warning("Active rule set, but no date_range hint. Passing.")
        # Apply defaults for optional fields
        for key in StationIO.OVERWATCH_DEFAULTS:
            if key not in station_conf:
                station_conf[key] = StationIO.OVERWATCH_DEFAULTS[key]

        # Check that referenced files exist
        for to_check in StationIO.FILE_CHECKS:
            if to_check in station_conf:
                if not os.path.exists(station_conf[to_check]):
                    self._l.error("*" * 60)
                    self._l.error(f"Error while checking configuration for {filename}")
                    self._l.error(
                        f"The filepath specified for {to_check} does not exist: {station_conf[to_check]}"
                    )
                    self._l.error("*" * 60)
                    raise FileNotFoundError(f"Missing file: {station_conf[to_check]}")

        # Normalize clip shows
        station_conf["clip_shows"] = self._normalize_clip_shows(station_conf["clip_shows"],
                                                                station_conf["schedule_increment"],
                                                                filename)
        # normalize meta hints and paths
        if "meta_hints" in station_conf:
            for hint in station_conf["meta_hints"]:
                if "tags" in hint:
                    output_tags = []
                    # make it a list of tags if it's a single string
                    if isinstance(hint["tags"], str):
                        hint["tags"] = [hint["tags"]]

                    for tag in hint["tags"]:
                        if Path(tag).is_absolute():
                            output_tags.append(tag)
                        else:
                            #then make it relative to the content_dir
                            new_tag = Path(station_conf["content_dir"]).joinpath(tag)
                            output_tags.append(str(new_tag))
                    hint["tags"] = output_tags
                else:
                    raise Exception(f"No meta_hints tag specified in {filename}")


                allowed = set(schedule_hint.META_HINT_KEYS) | {"tags", "exclusive"}
                unknown = set(hint.keys()) - allowed
                if unknown:
                    raise Exception(
                        f"Unknown meta_hints field(s) {sorted(unknown)} in {filename} - "
                        f"expected one of: {', '.join(sorted(allowed))}"
                    )

        # Add metadata flags
        station_conf["_has_catalog"] = station_conf["network_type"] not in StationIO.NO_CATALOG
        station_conf["_has_schedule"] = station_conf["network_type"] not in StationIO.NO_SCHEDULE

        return station_conf

    def _normalize_clip_shows(self, clip_shows, schedule_increment, filename):

        clip_dict = {}

        for entry in clip_shows:
            clip_tag = ""
            requested_duration = 0
            start_clip = None
            end_clip = None

            if isinstance(entry, str):
                # Simple string form - default to 1 hour
                clip_tag = entry
                requested_duration = 60
            else:
                # Dictionary form - extract tags and duration
                if "tags" in entry:
                    clip_tag = entry["tags"]
                    requested_duration = entry.get("duration", 60)
                    start_clip = entry.get("start_clip", None)
                    end_clip = entry.get("end_clip", None)
                else:
                    self._l.error("*" * 60)
                    self._l.error(f"Error while checking clip show configuration for {filename}")
                    self._l.error(f"Can't determine tag for input {entry}")
                    self._l.error("*" * 60)
                    raise ValueError(f"Invalid clip show entry: {entry}")

            # Determine fill target based on break strategy
            # go a little below if there will be commercials
            fill_target = 0.95 if schedule_increment else 1.0

            # Convert minutes to seconds and apply fill ratio
            target_seconds = (requested_duration * timings.MIN_1) * fill_target
            clip_dict[clip_tag] = {
                "tags": clip_tag,
                "duration": target_seconds,
                "total_duration": requested_duration * timings.MIN_1,
            }
            if start_clip:
                clip_dict[clip_tag]["start_clip"] = start_clip
                clip_dict[clip_tag]["end_clip"] = end_clip

        return clip_dict

    def load_and_process_all_stations(self):
        raw_configs = self.load_all_station_configs()
        processed_stations = []
        skipped = []

        for config_data in raw_configs:
            fname = config_data['filename']
            config = config_data['config']

            try:
                processed_conf = self._process_single_config(config, fname)
                if processed_conf:
                    processed_stations.append(processed_conf)
            except Exception as e:
                network_name = config.get("station_conf", {}).get("network_name")
                self._l.error("*" * 60)
                self._l.error(f"Skipping station configuration: {fname}")
                self._l.error(f"Station will not be live until this is fixed: {e}")
                self._l.error("*" * 60)
                skipped.append({
                    "filename": fname,
                    "network_name": network_name,
                    "error": str(e),
                })

        return processed_stations, skipped

    def validate_station_config(self, config_data):

        errors = []

        # Check that station_conf wrapper exists
        if "station_conf" not in config_data:
            errors.append("Configuration must have a 'station_conf' top-level key")
            return False, errors

        station_conf = config_data["station_conf"]

        # Check required fields
        if "network_name" not in station_conf:
            errors.append("'network_name' is required")
        if "channel_number" not in station_conf:
            errors.append("'channel_number' is required")

        # Validate with JSON schema if available
        try:
            import jsonschema
            schema = self.load_schema()
            if schema:
                try:
                    jsonschema.validate(config_data, schema)
                except jsonschema.ValidationError as e:
                    errors.append(f"Schema validation error: {e.message}")
                except Exception as e:
                    self._l.error(f"Error during schema validation: {e}")
                    errors.append(f"Schema validation error: {str(e)}")
            else:
                self._l.warning("Could not load station_config_schema.json for validation")
        except ImportError:
            # jsonschema not installed - return error with installation instructions
            error_msg = (
                "The 'jsonschema' library is required for station configuration validation. "
                "Please install it by running the installer or: pip install jsonschema"
            )
            self._l.error(error_msg)
            errors.append(error_msg)

        # Warn about missing files (don't fail, just warn)
        for to_check in StationIO.FILE_CHECKS:
            if to_check in station_conf:
                if not os.path.exists(station_conf[to_check]):
                    warning = f"File not found: {station_conf[to_check]} (referenced in '{to_check}')"
                    self._l.warning(warning)
                    # Don't add to errors, just log warning

        if errors:
            return False, errors
        return True, []

    def load_main_config_schema(self):
        with open(MAIN_CONFIG_SCHEMA_PATH) as f:
            return json.load(f)

    def unknown_main_config_keys(self, conf):
        import difflib

        if not isinstance(conf, dict):
            return []
        known = list(self.load_main_config_schema()["properties"])
        unknown = []
        for key in conf:
            if key not in known:
                matches = difflib.get_close_matches(key, known, n=1)
                unknown.append({"key": key, "suggestion": matches[0] if matches else None})
        return unknown

    def validate_main_config(self, conf):
        import jsonschema
        from fs42.preemption import parse_when
        from fs42.station_manager import DEFAULT_DAY_PARTS

        validator = jsonschema.Draft7Validator(self.load_main_config_schema())
        errors = sorted(validator.iter_errors(conf), key=lambda e: [str(p) for p in e.path])
        if errors:
            error = errors[0]
            path = ".".join(str(p) for p in error.path)
            message = error.message
            if error.validator in ("pattern", "minLength") and path in MAIN_CONFIG_PATTERN_MESSAGES:
                message = MAIN_CONFIG_PATTERN_MESSAGES[path]
            return False, f"{path}: {message}" if path else message

        for i, pattern_config in enumerate(conf.get("title_patterns", [])):
            try:
                re.compile(pattern_config["pattern"])
            except re.error as e:
                return False, f"title_patterns.{i}.pattern: not a valid regular expression ({e})"

        for i, word in enumerate(conf.get("title_uppercase_words", [])):
            if re.search(r"[\s._-]", word):
                return False, (f"title_uppercase_words.{i}: '{word}' must be a single word "
                               "without spaces, dots, dashes or underscores")

        for i, preemption in enumerate(conf.get("preemptions", [])):
            try:
                parse_when(preemption["when"])
            except ValueError:
                return False, (f"preemptions.{i}.when: '{preemption['when']}' isn't a valid date and time. "
                               "Use a format like '2026-12-31T23:50:00', or '12-31T23:50:00' for every year.")

        holidays = conf.get("custom_holidays", {})
        for name, date in holidays.items():
            if not (schedule_hint.CustomHolidayHint.fixed_pattern.match(date)
                    or schedule_hint.CustomHolidayHint.ordinal_pattern.match(date)):
                return False, (f"custom_holidays.{name}: '{date}' isn't a date FieldStation42 understands. "
                               "Use a month and day like 'December 25' or a rule like '4th thursday november'.")

        try:
            schedule_hint.validate_custom_holiday_names(holidays, conf.get("day_parts", DEFAULT_DAY_PARTS).keys())
        except ValueError as e:
            return False, f"custom_holidays: {e}"

        return True, None

    def save_station_config(self, network_name, config_data, is_update=False):

        # Validate the configuration
        is_valid, errors = self.validate_station_config(config_data)
        if not is_valid:
            error_msg = "; ".join(errors)
            self._l.error(f"Validation failed for station '{network_name}': {error_msg}")
            return False, f"Validation failed: {error_msg}", None

        station_conf = config_data["station_conf"]

        # Check uniqueness
        exclude_name = network_name if is_update else None
        is_unique, uniqueness_error = self._check_uniqueness(
            station_conf["channel_number"],
            station_conf["network_name"],
            exclude_name=exclude_name
        )
        if not is_unique:
            return False, uniqueness_error, None

        # Get file path - for updates, find the actual file on disk rather than
        # deriving the name, so we write back to the same file regardless of
        # whether the filename matches the network_name inside the config.
        old_file_path = None
        if is_update:
            actual_path = self.find_config_by_network_name(network_name)
            file_path = actual_path if actual_path else self.get_config_file_path(network_name)

            # Check if we're also renaming the network_name
            if network_name != station_conf["network_name"]:
                old_file_path = file_path
                file_path = self.get_config_file_path(station_conf["network_name"])
        else:
            file_path = self.get_config_file_path(network_name)

        # Write the configuration
        success, message = self.write_station_config(file_path, config_data)

        if not success:
            return False, message, None

        # If this was a rename, delete the old file
        if old_file_path and old_file_path != file_path and os.path.exists(old_file_path):
            os.remove(old_file_path)
            self._l.info(f"Removed old configuration file: {old_file_path}")

        return True, "Station configuration saved successfully", file_path

    def remove_station_config(self, network_name):

        file_path = self.find_config_by_network_name(network_name)

        if file_path is None:
            msg = f"Station '{network_name}' not found"
            self._l.warning(msg)
            return False, msg

        # Delete the file
        success, message = self.delete_station_file(file_path)

        if not success:
            return False, message

        return True, f"Station '{network_name}' deleted successfully"

    def _check_uniqueness(self, channel_number, network_name, exclude_name=None):

        existing_stations = [raw.get("station_conf", {}) for raw in self.list_raw_station_configs()]

        # Check channel number uniqueness
        for station in existing_stations:
            if exclude_name and station.get("network_name") == exclude_name:
                continue
            if station.get("channel_number") == channel_number:
                msg = f"Channel number {channel_number} is already used by station '{station.get('network_name')}'"
                self._l.warning(msg)
                return False, msg

        # Check network name uniqueness
        for station in existing_stations:
            if exclude_name and station.get("network_name") == exclude_name:
                continue
            if station.get("network_name") == network_name:
                msg = f"Network name '{network_name}' already exists"
                self._l.warning(msg)
                return False, msg

        return True, None
