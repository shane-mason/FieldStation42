import datetime
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from fs42.fluid_objects import FileRepoEntry
from fs42.fluid_statements import FluidStatements

NOW = datetime.datetime(2026, 12, 1, 12, 0)
MTIME = 1764590400.0


def _entry(path, size, last_mod=MTIME):
    entry = FileRepoEntry()
    entry.path = path
    entry.size = size
    entry.last_mod = last_mod
    return entry


@pytest.fixture
def connection():
    conn = sqlite3.connect(":memory:")
    FluidStatements.init_db(conn)
    for path in ("/media/changed.mp4", "/media/unchanged.mp4"):
        conn.execute(
            "INSERT INTO file_meta VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (path, 1320.0, 1000, NOW, MTIME, NOW, NOW, "", "video"),
        )
        FluidStatements.add_chapter_points(conn, path, [])
        conn.execute("INSERT INTO break_points VALUES (?, ?, ?)", (path, "[]", NOW))
    conn.commit()
    yield conn
    conn.close()


def _cached_paths(conn, table):
    return {row[0] for row in conn.execute(f"SELECT path FROM {table}")}


def test_changed_file_drops_cached_chapters_and_breaks(connection):
    with patch("fs42.fluid_statements.MediaProcessor") as mp:
        mp.process_one.return_value = SimpleNamespace(duration=1330.0)
        mp.get_media_type.return_value = "video"
        mp.extract_metadata.return_value = None
        FluidStatements.iterate_file_entries(
            connection,
            [_entry("/media/changed.mp4", 2000, MTIME + 3600), _entry("/media/unchanged.mp4", 1000)],
        )

    assert _cached_paths(connection, "chapter_points") == {"/media/unchanged.mp4"}
    assert _cached_paths(connection, "break_points") == {"/media/unchanged.mp4"}
    size, duration = connection.execute("SELECT size, duration FROM file_meta WHERE path=?", ("/media/changed.mp4",)).fetchone()
    assert (size, duration) == (2000, 1330.0)


def test_failed_reprobe_keeps_cached_chapters_and_breaks(connection):
    with patch("fs42.fluid_statements.MediaProcessor") as mp:
        mp.process_one.return_value = None
        FluidStatements.iterate_file_entries(connection, [_entry("/media/changed.mp4", 2000)])

    both = {"/media/changed.mp4", "/media/unchanged.mp4"}
    assert _cached_paths(connection, "chapter_points") == both
    assert _cached_paths(connection, "break_points") == both
