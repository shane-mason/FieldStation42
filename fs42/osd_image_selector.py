import random
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from fs42 import temporal_media

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOGO_DIR = "runtime/osd-images"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".bmp"}


@dataclass
class ImageChoice:
    path: Path
    reason: str
    candidates: list[Path] = field(default_factory=list)


def list_images(directory):
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS)


def is_multi(setting):
    return str(setting or "").lower() in ("multi", "random")


def station_logo_dir(station):
    if not station.get("logo_dir"):
        return None
    return PROJECT_ROOT / (station.get("content_dir") or "") / station["logo_dir"]


def _subdirs(directory):
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.iterdir() if p.is_dir())


def _tag_dir(base_dir, tag):
    tag = tag.strip()
    if not tag:
        return None
    safe = tag
    for char in " /\\:":
        safe = safe.replace(char, "_")
    return next((base_dir / name for name in (safe, tag) if (base_dir / name).is_dir()), None)


def _playing_tag(station, file_path):
    """The folder under content_dir that the playing file is in."""
    if not file_path:
        return None

    content_dir = station.get("content_dir")
    if not content_dir:
        return Path(file_path).parent.name

    file_parts = Path(file_path).parts
    content_parts = Path(content_dir).parts
    for i in range(len(file_parts) - len(content_parts) + 1):
        if file_parts[i:i + len(content_parts)] == content_parts:
            tag_index = i + len(content_parts)
            return file_parts[tag_index] if tag_index < len(file_parts) - 1 else None
    return None


def _scheduled_tag(station, now):
    day = station.get(now.strftime("%A").lower())
    if not isinstance(day, dict):
        return None

    hours = [int(h) for h in day if str(h).isdigit() and int(h) <= now.hour]
    slot = day.get(str(max(hours))) if hours else None
    if not isinstance(slot, dict):
        return None

    tags = slot.get("tags") or slot.get("tag")
    if isinstance(tags, (list, tuple)):
        tags = tags[0] if tags else None
    return str(tags) if tags else None


def _find_tag_dir(base_dir, station, file_path, now):
    for tag in (_playing_tag(station, file_path), _scheduled_tag(station, now)):
        match = _tag_dir(base_dir, tag) if tag else None
        if match:
            return match
    return None


def _daypart_dirs(directory, day_parts, now):
    matches = [d for d in _subdirs(directory) if temporal_media.is_matching_daypart(d.name, day_parts, now)]
    return sorted(matches, key=lambda d: not temporal_media.is_named_daypart(d.name, day_parts))


def _weekday_dirs(directory, day_parts, now):
    dirs = []
    for day_dir in _subdirs(directory):
        if day_dir.name.lower() == now.strftime("%A").lower():
            dirs += _daypart_dirs(day_dir, day_parts, now) + [day_dir]
    return dirs + _daypart_dirs(directory, day_parts, now)


def _temporal_groups(base_dir, day_parts, now):
    """Matching folders, most specific first: one group per date folder, then one for weekdays and day parts."""
    dated = [(temporal_media.date_match(d.name, now.date()), d) for d in _subdirs(base_dir)]
    dated = sorted((rank, d) for rank, d in dated if rank is not None)
    groups = [_weekday_dirs(d, day_parts, now) + [d] for _, d in dated]
    groups.append(_weekday_dirs(base_dir, day_parts, now))
    return groups


def select_image(base_dir, default_image=None, multi=False, station=None, file_path=None, now=None):
    """
    Pick the image to show from base_dir. Folder order, most specific first:
      <tag>, <date>/<weekday>/<day part>, <date>/<weekday>, <date>/<day part>, <date>,
      <weekday>/<day part>, <weekday>, <da Conso part>, base_dir
    <date> is a date, month or date rnge. Folders without images are skipped
    """
    base_dir = Path(base_dir)
    station = station or {}
    now = now or datetime.now()

    tag_dir = _find_tag_dir(base_dir, station, file_path, now)
    tag_dirs = [tag_dir] if tag_dir else []
    groups = _temporal_groups(base_dir, temporal_media.get_day_parts(), now)

    if multi:
        # one pool from the tag folder and the most specific group that has images
        group = next((g for g in groups if any(list_images(d) for d in g)), [])
        dirs = [d for d in dict.fromkeys(tag_dirs + group) if list_images(d)]
        pool = [image for d in dirs for image in list_images(d)]
        if pool:
            reason = ", ".join(str(d.relative_to(base_dir)) for d in dirs)
            return ImageChoice(random.choice(pool), reason, pool)
    else:
        for directory in tag_dirs + [d for group in groups for d in group]:
            images = list_images(directory)
            if images:
                return _pick_from(directory, images, default_image, str(directory.relative_to(base_dir)))

    images = list_images(base_dir)
    if multi:
        return ImageChoice(random.choice(images), "base folder", images) if images else None
    return _pick_from(base_dir, images, default_image, "base folder")


def _pick_from(directory, images, default_image, reason):
    if default_image and (directory / default_image).is_file():
        path = directory / default_image
        return ImageChoice(path, reason, [path])
    return ImageChoice(random.choice(images), reason, images) if images else None


def select_station_logo(station, file_path=None, now=None):
    base_dir = station_logo_dir(station)
    if base_dir is None:
        return None
    return select_image(
        base_dir, station.get("default_logo"), is_multi(station.get("multi_logo")), station, file_path, now
    )


def select_global_logo(logo_dir=None, default_logo=None, multi_logo=None, station=None, file_path=None, now=None):
    if default_logo and not logo_dir:
        path = Path(default_logo)
        return ImageChoice(path, "default_logo", [path]) if path.is_file() else None
    return select_image(
        PROJECT_ROOT / (logo_dir or DEFAULT_LOGO_DIR), default_logo, is_multi(multi_logo), station, file_path, now
    )
