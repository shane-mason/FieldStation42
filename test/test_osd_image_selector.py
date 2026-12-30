from datetime import datetime

import pytest

import fs42.osd_image_selector as selector
from fs42.station_manager import DEFAULT_DAY_PARTS, StationManager

OCTOBER_FRIDAY_PRIME = datetime(2026, 10, 16, 20)
CHRISTMAS = datetime(2026, 12, 25, 12)


@pytest.fixture
def logos(tmp_path, monkeypatch):
    monkeypatch.setitem(StationManager().server_conf, "day_parts", dict(DEFAULT_DAY_PARTS))
    monkeypatch.setattr(selector, "PROJECT_ROOT", tmp_path)
    base = tmp_path / "runtime/osd-images"
    base.mkdir(parents=True)
    return base


def touch(base, *names):
    for name in names:
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def pick(base, now, **kwargs):
    choice = selector.select_image(base, now=now, **kwargs)
    return choice and str(choice.path.relative_to(base))


def test_hierarchy(logos):
    station = {"content_dir": "catalog/ABC"}
    levels = [
        "gameshow/a.png",
        "October/Friday/prime/a.png",
        "October/Friday/a.png",
        "October/prime/a.png",
        "October/a.png",
        "Friday/prime/a.png",
        "Friday/a.png",
        "prime/a.png",
        "a.png",
    ]
    touch(logos, *levels)
    for level in levels:
        assert pick(logos, OCTOBER_FRIDAY_PRIME, station=station, file_path="catalog/ABC/gameshow/x.mp4") == level
        (logos / level).unlink()
    assert pick(logos, OCTOBER_FRIDAY_PRIME) is None


@pytest.mark.parametrize("when,expected", [
    (datetime(2026, 10, 14), "a.png"),
    (datetime(2026, 10, 15), "October 15 - November 2/a.png"),
    (datetime(2026, 11, 2), "October 15 - November 2/a.png"),
    (datetime(2026, 11, 3), "a.png"),
])
def test_range_crosses_months(logos, when, expected):
    touch(logos, "a.png", "October 15 - November 2/a.png")
    assert pick(logos, when) == expected


def test_overlapping_dates_use_most_specific(logos):
    touch(logos, "December/a.png", "December 20 - December 26/a.png", "December 25/a.png")
    assert pick(logos, CHRISTMAS) == "December 25/a.png"
    assert pick(logos, datetime(2026, 12, 22)) == "December 20 - December 26/a.png"
    assert pick(logos, datetime(2026, 12, 2)) == "December/a.png"


def test_empty_month_falls_through_to_weekday(logos):
    (logos / "October").mkdir()
    touch(logos, "a.png", "Friday/a.png")
    assert pick(logos, OCTOBER_FRIDAY_PRIME) == "Friday/a.png"


def test_hour_range_yields_to_named_day_part(logos):
    touch(logos, "18-23/a.png")
    assert pick(logos, OCTOBER_FRIDAY_PRIME) == "18-23/a.png"
    touch(logos, "prime/a.png")
    assert pick(logos, OCTOBER_FRIDAY_PRIME) == "prime/a.png"


@pytest.mark.parametrize("folder", ["Late Night", "Late_Night", "late_night"])
def test_day_part_with_spaces(logos, monkeypatch, folder):
    monkeypatch.setitem(StationManager().server_conf, "day_parts", {"Late Night": range(20, 23)})
    touch(logos, f"{folder}/a.png")
    assert pick(logos, OCTOBER_FRIDAY_PRIME) == f"{folder}/a.png"


def test_tag_from_schedule(logos):
    station = {"friday": {"18": {"tags": ["game shows", "news"]}}}
    touch(logos, "a.png", "game_shows/a.png")
    assert pick(logos, OCTOBER_FRIDAY_PRIME, station=station) == "game_shows/a.png"
    assert pick(logos, CHRISTMAS, station=station) == "a.png"


def test_default_image_wins_within_a_folder(logos):
    touch(logos, "a.png", "b.png", "October/a.png", "October/b.png")
    assert pick(logos, OCTOBER_FRIDAY_PRIME, default_image="b.png") == "October/b.png"
    assert pick(logos, CHRISTMAS, default_image="b.png") == "b.png"


def test_multi_pools_only_the_most_specific_dates(logos):
    touch(logos, "a.png", "December/a.png", "December 20 - December 26/a.png", "December 20 - December 26/b.png")
    choice = selector.select_image(logos, multi=True, now=CHRISTMAS)
    assert {str(p.relative_to(logos)) for p in choice.candidates} == {
        "December 20 - December 26/a.png", "December 20 - December 26/b.png",
    }


def test_global_config_forms(logos, tmp_path):
    touch(logos, "a.png")
    touch(tmp_path, "one.png", "other/a.png", "other/b.png")
    pick_global = selector.select_global_logo

    assert pick_global().path == logos / "a.png"
    assert pick_global(default_logo=str(tmp_path / "one.png")).path == tmp_path / "one.png"
    assert pick_global(default_logo=str(tmp_path / "missing.png")) is None
    assert pick_global(logo_dir="other", default_logo="b.png").path == tmp_path / "other/b.png"


def test_global_without_a_folder_shows_nothing(logos):
    logos.rmdir()
    assert selector.select_global_logo() is None


@pytest.mark.parametrize("now", [OCTOBER_FRIDAY_PRIME, CHRISTMAS])
@pytest.mark.parametrize("multi", ["single", "random"])
def test_station_and_global_choose_alike(logos, now, multi):
    touch(logos, "a.png", "b.png", "October/a.png", "October/b.png", "Friday/a.png")
    settings = {"logo_dir": "runtime/osd-images", "default_logo": "b.png", "multi_logo": multi}
    station = selector.select_station_logo(settings, now=now)
    shared = selector.select_global_logo(**settings, now=now)
    assert (station.reason, station.candidates) == (shared.reason, shared.candidates)


def test_station_logo_dir_is_under_content_dir(tmp_path, logos):
    station = {"content_dir": "catalog/ABC", "logo_dir": "logos"}
    assert selector.station_logo_dir(station) == tmp_path / "catalog/ABC/logos"
    assert selector.select_station_logo({"content_dir": "catalog/ABC"}) is None
