import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from fs42.osd.osd_config import (
    MOMENTS,
    OsdConfigError,
    StatusDisplayConfig,
    moments_for,
    parse_osd_config,
    with_default_volume,
)

CONFIG_PATH = Path("osd/osd.json")
PREVIEW_PATH = Path("runtime/osd_preview.json")
STATUS_PATH = Path("runtime/osd_status.json")

MAX_PREVIEW_SECONDS = 120


def _signature(path):
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size, stat.st_ino)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(data))
    os.replace(temp, path)


class ConfigFile:
    """Watches osd.json, keeping the last good layout when the file's bad"""

    def __init__(self, path=CONFIG_PATH):
        self.path = Path(path)
        self.configs: list[BaseModel] = with_default_volume([StatusDisplayConfig()])
        self.error: str | None = None
        self._signature = object()

    def poll(self) -> bool:
        """True when there is a new layout to show"""
        signature = _signature(self.path)
        if signature == self._signature:
            return False
        self._signature = signature

        try:
            if signature is None:
                configs = [StatusDisplayConfig()]
            else:
                configs = parse_osd_config(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as e:
            self.error = str(e) if isinstance(e, OsdConfigError) else f"{self.path} can't be read: {e}"
            print(f"[ERROR] {self.error}")
            return False

        self.error = None
        self.configs = with_default_volume(configs)
        return True


@dataclass
class Preview:
    id: str | None
    expires_at: float
    configs: list[BaseModel]


class PreviewFile:
    """Watches for a draft layout to show for a few seconds in place of the saved one"""

    def __init__(self, path=PREVIEW_PATH):
        self.path = Path(path)
        self.current: Preview | None = None
        self.error: str | None = None
        self._signature = None

    def poll(self, now=None) -> bool:
        """True when a preview starts, changes or ends"""
        now = time.time() if now is None else now
        previous = self.current

        signature = _signature(self.path)
        if signature != self._signature:
            self._signature = signature
            self.error = None
            self.current = self._read(now) if signature else None

        if self.current and now >= self.current.expires_at:
            self.current = None
            self._discard()

        return self.current is not previous

    def _read(self, now):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("the preview must be an object")

            expires_at = float(data.get("expires_at") or 0)
            if now >= expires_at:
                self._discard()
                return None

            moment = data.get("moment")
            if moment is not None and moment not in MOMENTS:
                raise ValueError(f"moment must be one of {', '.join(MOMENTS)}")

            configs = with_default_volume(parse_osd_config(data.get("items")))
        except (OSError, TypeError, ValueError) as e:
            self.error = str(e)
            print(f"[ERROR] OSD preview: {self.error}")
            return None

        if moment:
            configs = [config for config in configs if moment in moments_for(config)]
        return Preview(data.get("id"), min(expires_at, now + MAX_PREVIEW_SECONDS), configs)

    def _discard(self):
        try:
            self.path.unlink(missing_ok=True)
        except OSError as e:
            print(f"[WARNING] Could not remove {self.path}: {e}")
        self._signature = _signature(self.path)
