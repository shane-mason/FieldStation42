import asyncio
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from fs42.fs42_server.api import ppv


@pytest.fixture
def content_dir(tmp_path):
    (tmp_path / "Top Movie.mp4").write_bytes(b"")
    (tmp_path / "notes.txt").write_text("")
    horror = tmp_path / "Horror"
    horror.mkdir()
    (horror / "Scary One.mkv").write_bytes(b"")
    (horror / "Scary Two.mp4").write_bytes(b"")
    (horror / "Scary One.jpg").write_bytes(b"jpg")
    (tmp_path / "Empty").mkdir()
    (tmp_path / "Empty" / "readme.txt").write_text("")
    return tmp_path


@pytest.fixture(autouse=True)
def no_tmdb():
    helper = MagicMock()
    helper.is_configured.return_value = False
    with patch("fs42.fs42_server.api.ppv.get_tmdb_helper", return_value=helper):
        yield


def _station(content_dir):
    manager = MagicMock()
    manager.return_value.station_by_channel.return_value = {
        "network_name": "PPV",
        "content_dir": str(content_dir),
    }
    return patch("fs42.fs42_server.api.ppv.StationManager", manager)


def _get(content_dir, category=None):
    with _station(content_dir):
        return asyncio.run(ppv.get_ppv_content(70, category=category))


def test_flat_folder_has_no_categories(tmp_path):
    (tmp_path / "Movie.mp4").write_bytes(b"")
    response = _get(tmp_path)
    assert [c.filename for c in response.contents] == ["Movie.mp4"]
    assert response.categories == []


def test_top_level_lists_movies_and_nonempty_categories(content_dir):
    response = _get(content_dir)
    assert [c.filename for c in response.contents] == ["Top Movie.mp4"]
    assert [(c.name, c.content_count) for c in response.categories] == [("Horror", 2)]


def test_category_returns_its_movies(content_dir):
    response = _get(content_dir, "Horror")
    assert [c.filename for c in response.contents] == ["Scary One.mkv", "Scary Two.mp4"]
    assert response.categories == []
    poster = response.contents[0]
    assert poster.has_image
    assert poster.image_url == "/ppv/image/70/Scary%20One.jpg?category=Horror"


@pytest.mark.parametrize("category", ["..", "../x", "Horror/..", "Missing", ""])
def test_bad_category_is_404(content_dir, category):
    with pytest.raises(HTTPException) as err:
        _get(content_dir, category)
    assert err.value.status_code == 404


def test_image_endpoint_serves_from_category(content_dir):
    with _station(content_dir):
        response = asyncio.run(ppv.get_ppv_image(70, "Scary One.jpg", category="Horror"))
    assert response.path == str(content_dir / "Horror" / "Scary One.jpg")


def test_image_endpoint_rejects_bad_category(content_dir):
    with _station(content_dir):
        with pytest.raises(HTTPException) as err:
            asyncio.run(ppv.get_ppv_image(70, "Scary One.jpg", category=".."))
    assert err.value.status_code == 404
