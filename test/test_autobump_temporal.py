import logging
import os
import urllib.parse
from datetime import datetime

import pytest

from fs42.autobump_agent import AutoBumpAgent
from fs42.station_manager import DEFAULT_DAY_PARTS, StationManager


@pytest.fixture
def bump(tmp_path, monkeypatch):
    # StationManager is a singleton: build it before leaving the repo directory
    station_manager = StationManager()
    monkeypatch.setitem(station_manager.server_conf, "day_parts", dict(DEFAULT_DAY_PARTS))
    monkeypatch.setitem(station_manager.server_conf, "server_port", 4242)
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "fs42" / "fs42_server" / "static" / "bump"
    root.mkdir(parents=True)
    return root


def touch(root, *paths):
    for path in paths:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.touch()


def pick(key, value, when=None):
    query = AutoBumpAgent.generate_bump_query({"title": "T", key: value}, when)
    return urllib.parse.parse_qs(query).get(key, [None])[0]


def picks(key, value, when=None, runs=30):
    return {pick(key, value, when) for _ in range(runs)}


def url(path):
    return f"http://127.0.0.1:4242/static/bump/{path}"


class TestDatePriority:

    @pytest.mark.parametrize("when, expected", [
        (datetime(2026, 12, 25, 12), "themes/December 25.mp3"),
        (datetime(2026, 12, 22, 12), "themes/December 20 - December 31.mp3"),
        (datetime(2026, 12, 5, 12), "themes/December/song.mp3"),
    ])
    def test_exact_date_beats_range_beats_month(self, bump, when, expected):
        touch(bump, "themes/December 25.mp3", "themes/December 20 - December 31.mp3", "themes/December/song.mp3")
        assert pick("bg_music", "themes", when) == url(expected)

    def test_range_longer_than_month_defers_to_month(self, bump):
        touch(bump, "themes/November 15 - January 15.mp3", "themes/December/song.mp3")
        assert pick("bg_music", "themes", datetime(2026, 12, 5, 12)) == url("themes/December/song.mp3")

    def test_exact_date_folder_beats_month_file(self, bump):
        touch(bump, "themes/December 25/xmas_day.mp3", "themes/December.mp3")
        assert pick("bg_music", "themes", datetime(2026, 12, 25, 12)) == url("themes/December 25/xmas_day.mp3")

    def test_exact_date_folder_beats_month_daypart(self, bump):
        touch(bump, "themes/December 25/xmas_day.mp3", "themes/December/prime.mp3")
        assert pick("bg_music", "themes", datetime(2026, 12, 25, 20)) == url("themes/December 25/xmas_day.mp3")

    def test_range_wraps_new_year(self, bump):
        touch(bump, "themes/December 26 - January 2.mp3", "themes/plain.mp3")
        assert pick("bg_music", "themes", datetime(2027, 1, 1, 12)) == url("themes/December 26 - January 2.mp3")


class TestDayparts:

    @pytest.mark.parametrize("hour, expected", [
        (8, "themes/December/morning.mp3"),
        (20, "themes/December/prime.mp3"),
        (12, "themes/December/song.mp3"),
    ])
    def test_daypart_files_in_month_folder(self, bump, hour, expected):
        touch(bump, "themes/December/morning.mp3", "themes/December/prime.mp3", "themes/December/song.mp3")
        assert picks("bg_music", "themes", datetime(2026, 12, 5, hour)) == {url(expected)}

    @pytest.mark.parametrize("hour, expected", [
        (20, "themes/prime/evening.mp3"),
        (12, "themes/plain.mp3"),
    ])
    def test_daypart_folder_at_root(self, bump, hour, expected):
        touch(bump, "themes/prime/evening.mp3", "themes/plain.mp3")
        assert picks("bg_music", "themes", datetime(2026, 7, 4, hour)) == {url(expected)}


class TestRootFallback:

    def test_skips_date_and_daypart_names(self, bump):
        touch(bump, "themes/July.mp3", "themes/December 25.mp3", "themes/morning.mp3",
              "themes/18-23.mp3", "themes/plain.mp3")
        assert picks("bg_music", "themes", datetime(2026, 3, 3, 12)) == {url("themes/plain.mp3")}

    def test_abbreviated_month_is_ordinary_media(self, bump):
        touch(bump, "themes/Dec.mp3")
        assert pick("bg_music", "themes", datetime(2026, 7, 4, 12)) == url("themes/Dec.mp3")

    def test_no_time_uses_current_month(self, bump):
        month = datetime.now().strftime("%B")
        touch(bump, f"themes/{month}/song.mp3", "themes/plain.mp3")
        assert picks("bg_music", "themes") == {url(f"themes/{month}/song.mp3")}


class TestLocations:

    def test_bare_music_filename_uses_music_folder_without_warning(self, bump, caplog):
        touch(bump, "music/logo2.mp3")
        with caplog.at_level(logging.WARNING):
            assert pick("bg_music", "logo2.mp3") == url("music/logo2.mp3")
        assert not [record for record in caplog.records if record.name == "AUTOBUMP"]

    def test_missing_file_warns(self, bump, caplog):
        with caplog.at_level(logging.WARNING):
            assert pick("bg_music", "missing.mp3") == url("music/missing.mp3")
        assert "Configured music media not found: missing.mp3" in caplog.text

    @pytest.mark.parametrize("key, value, expected", [
        ("bg_music", "dup.mp3", "music/dup.mp3"),
        ("bg_video", "dup.webm", "video/dup.webm"),
    ])
    def test_type_folder_wins_over_bump_root(self, bump, key, value, expected):
        touch(bump, "music/dup.mp3", "dup.mp3", "video/dup.webm", "dup.webm")
        assert pick(key, value) == url(expected)

    def test_video_path_prefers_video_folder(self, bump):
        touch(bump, "video/dup.webm", "dup.webm")
        assert AutoBumpAgent.resolve_bg_video_path("dup.webm") == os.path.join(
            "fs42", "fs42_server", "static", "bump", "video", "dup.webm")

    @pytest.mark.parametrize("folder, expected", [
        ("xmas", "music/xmas/carol.mp3"),
        ("shared", "shared/theme.mp3"),
    ])
    def test_folder_in_type_folder_or_bump_root(self, bump, folder, expected):
        touch(bump, "music/xmas/carol.mp3", "shared/theme.mp3")
        assert pick("bg_music", folder, datetime(2026, 7, 4, 12)) == url(expected)

    def test_symlinked_file_keeps_static_url(self, bump, tmp_path):
        real = tmp_path / "elsewhere" / "song.mp3"
        real.parent.mkdir()
        real.touch()
        (bump / "music").mkdir()
        os.symlink(real, bump / "music" / "linked.mp3")
        assert pick("bg_music", "linked.mp3") == url("music/linked.mp3")

    def test_folder_outside_static_is_not_used(self, bump, tmp_path, caplog):
        (tmp_path / "outside").mkdir()
        (tmp_path / "outside" / "song.mp3").touch()
        with caplog.at_level(logging.WARNING):
            assert pick("bg_music", "outside", datetime(2026, 7, 4, 12)) == url("music/outside")
        assert "Configured music media not found: outside" in caplog.text


class TestCss:

    def test_plain_filename_in_bump(self, bump):
        touch(bump, "custom.css")
        assert pick("css", "custom.css") == url("custom.css")

    @pytest.mark.parametrize("when, expected", [
        (datetime(2026, 12, 25, 12), url("themes/December 25.css")),
        (datetime(2026, 12, 5, 20), url("themes/December/prime.css")),
        (datetime(2026, 7, 4, 12), None),
    ])
    def test_folder_match_or_variation_default(self, bump, when, expected):
        touch(bump, "themes/December 25.css", "themes/December/prime.css", "themes/plain.css")
        assert pick("css", "themes", when) == expected
