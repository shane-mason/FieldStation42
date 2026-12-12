import contextlib
import datetime
import logging
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

sys.modules.setdefault("ffmpeg", MagicMock())

from fs42 import liquid_schedule  # noqa: E402
from fs42.liquid_blocks import LiquidBlock, LiquidOffAirBlock  # noqa: E402
from fs42.liquid_schedule import LiquidSchedule  # noqa: E402


@pytest.fixture(autouse=True)
def no_build_lock(monkeypatch):
    monkeypatch.setattr(liquid_schedule, "station_build_lock", lambda *a, **k: contextlib.nullcontext(False))


def _schedule(offset, existing_end):
    schedule = LiquidSchedule.__new__(LiquidSchedule)
    schedule.conf = {"network_name": "Offset", "network_type": "standard", "schedule_offset": offset}
    schedule._end_time = lambda: existing_end
    schedule.built = []
    schedule._fluid = lambda start, end: schedule.built.append((start, end))
    return schedule


def test_first_build_starts_at_midnight_plus_offset():
    schedule = _schedule(20, None)
    schedule._increment("day")
    midnight = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    assert schedule.built[0][0] == midnight + datetime.timedelta(minutes=20)


def test_continuing_build_starts_where_the_schedule_ends():
    existing_end = datetime.datetime(2026, 10, 11, 0, 20)
    schedule = _schedule(20, existing_end)
    schedule._increment("day")
    assert schedule.built[0][0] == existing_end


def test_repeated_builds_leave_no_gaps():
    end = None
    for _ in range(3):
        schedule = _schedule(20, end)
        schedule._increment("day")
        start, target_end = schedule.built[0]
        if end is not None:
            assert start == end
        end = target_end


def _build_across_offair(offset):
    # off air until 02:00 (shifted by offset), then 30 minute shows
    start = datetime.datetime(2026, 10, 11) + datetime.timedelta(minutes=offset)
    show = SimpleNamespace(title="show", tag="drama", realpath="/drama/show.mp4", duration=30 * 60)
    offair = SimpleNamespace(title="offair", tag="offair", realpath=None)

    schedule = LiquidSchedule.__new__(LiquidSchedule)
    schedule.conf = {"network_name": "Offset", "clip_shows": {}, "schedule_offset": offset}
    schedule._l = logging.getLogger("test-schedule-offset")
    schedule.catalog = SimpleNamespace(get_offair=lambda: offair)

    def slot_at(conf, when):
        hour = (when - datetime.timedelta(minutes=offset)).hour
        return ({}, 0) if hour < 2 else ({"tags": "drama"}, 1)

    def fill(slot, tag, mark, **kwargs):
        end = mark + datetime.timedelta(minutes=30)
        return LiquidBlock(show, mark, end), end, None

    schedule._fill = fill
    with patch.object(LiquidSchedule, "_build_exclusion_index", return_value={}), \
         patch("fs42.liquid_schedule.SlotReader.get_slot", side_effect=slot_at), \
         patch("fs42.liquid_schedule.LiquidAPI") as api, \
         patch("fs42.liquid_schedule.CatalogAPI"), \
         patch.object(LiquidBlock, "make_plan"), \
         patch.object(LiquidOffAirBlock, "make_plan"):
        schedule._fluid(start, start + datetime.timedelta(hours=4))
    return api.add_blocks.call_args[0][1]


@pytest.mark.parametrize("offset", [0, 5, 20])
def test_offair_blocks_keep_the_offset(offset):
    blocks = _build_across_offair(offset)
    assert [b.title for b in blocks[:2]] == ["Offair", "Offair"]
    assert all(b.start_time.minute % 30 == offset % 30 for b in blocks)
    assert all(a.end_time == b.start_time for a, b in zip(blocks, blocks[1:]))
