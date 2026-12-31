import json
import os

import pytest

from fs42.osd.osd_config import (
    LogoDisplayConfig,
    OsdConfigError,
    StatusDisplayConfig,
    VolumeDisplayConfig,
    moments_for,
    parse_osd_config,
    with_default_volume,
)
from fs42.osd.osd_files import MAX_PREVIEW_SECONDS, ConfigFile, PreviewFile

NOW = 1000.0


def save(path, data):
    path.write_text(data if isinstance(data, str) else json.dumps(data))
    # keep each save distinct even when they land in the same clock tick
    save.ticks += 1
    os.utime(path, ns=(save.ticks, save.ticks))


save.ticks = 1


@pytest.mark.parametrize("name", sorted(os.listdir("osd/examples")))
def test_examples_are_valid(name):
    with open(f"osd/examples/{name}") as f:
        assert parse_osd_config(json.load(f))


def test_untyped_item_is_text_and_hybrid_is_two_items():
    configs = parse_osd_config([{"font_size": 12}, {"type": "HybridDisplay", "halign": "RIGHT"}])
    assert [type(c) for c in configs] == [StatusDisplayConfig, LogoDisplayConfig, StatusDisplayConfig]


def test_unknown_type_is_skipped():
    assert parse_osd_config([{"type": "Nope"}]) == []


def test_errors_name_every_item_and_field():
    with pytest.raises(OsdConfigError) as e:
        parse_osd_config([{"font_size": "big"}, {"type": "LogoDisplay", "halign": "MIDDLE"}, 7])
    assert len(e.value.errors) == 3
    assert e.value.errors[0].startswith("item 1 (StatusDisplay): font_size:")
    assert e.value.errors[1].startswith("item 2 (LogoDisplay): halign:")
    assert "'CENTER'" in e.value.errors[1]


@pytest.mark.parametrize("text", ["{title", "{}", "{0}"])
def test_bad_template_is_rejected(text):
    with pytest.raises(OsdConfigError):
        parse_osd_config([{"format_text": text}])


def test_default_volume_matches_first_text_color():
    configs = with_default_volume(parse_osd_config([{"text_color": [1, 2, 3, 4]}]))
    assert configs[-1].color == (1, 2, 3, 4)
    own = [VolumeDisplayConfig()]
    assert with_default_volume(own) == own


def test_config_reloads_and_keeps_last_good_layout(tmp_path):
    path = tmp_path / "osd.json"
    save(path, [{"font_size": 50}])
    config = ConfigFile(path)
    assert config.poll() and config.configs[0].font_size == 50
    assert not config.poll()

    for bad in ("[{", [{"font_size": "big"}], {"font_size": 1}):
        save(path, bad)
        assert not config.poll()
        assert config.error and config.configs[0].font_size == 50

    save(path, [{"font_size": 60}])
    assert config.poll() and config.error is None and config.configs[0].font_size == 60


def test_bad_or_missing_config_at_startup_uses_the_default(tmp_path):
    path = tmp_path / "osd.json"
    missing = ConfigFile(path)
    assert missing.poll() and missing.error is None
    save(path, "nope")
    bad = ConfigFile(path)
    assert not bad.poll() and bad.error
    assert missing.configs == bad.configs == with_default_volume([StatusDisplayConfig()])


def test_preview_starts_expires_and_is_removed(tmp_path):
    path = tmp_path / "preview.json"
    preview = PreviewFile(path)
    assert not preview.poll(NOW)

    save(path, {"id": "a", "expires_at": NOW + 10, "items": [{"font_size": 99}]})
    assert preview.poll(NOW) and preview.current.id == "a"
    assert not preview.poll(NOW + 5)
    assert preview.poll(NOW + 10) and preview.current is None
    assert not path.exists()
    assert not preview.poll(NOW + 11)


def test_preview_ends_early_when_the_file_is_removed(tmp_path):
    path = tmp_path / "preview.json"
    preview = PreviewFile(path)
    save(path, {"expires_at": NOW + 10, "items": []})
    assert preview.poll(NOW)
    path.unlink()
    assert preview.poll(NOW + 1) and preview.current is None


def test_stale_bad_and_overlong_previews(tmp_path):
    path = tmp_path / "preview.json"
    preview = PreviewFile(path)

    save(path, {"expires_at": NOW - 1, "items": []})
    assert not preview.poll(NOW) and not path.exists() and preview.error is None

    for bad in ("{", [], {"expires_at": NOW + 5}, {"expires_at": NOW + 5, "items": [], "moment": "lunch"}):
        save(path, bad)
        assert not preview.poll(NOW) and preview.error

    save(path, {"expires_at": NOW + 99999, "items": []})
    assert preview.poll(NOW) and preview.error is None
    assert preview.current.expires_at == NOW + MAX_PREVIEW_SECONDS


@pytest.mark.parametrize("item,moments", [
    ({}, {"channel_change", "streaming"}),
    ({"format_text": "{title}"}, {"channel_change", "commercial", "streaming"}),
    ({"socket_file": "runtime/press.socket"}, {"typing"}),
    ({"socket_file": "runtime/stream_metadata.socket", "display_time": 3600}, {"streaming"}),
    ({"type": "LogoDisplay"}, {"channel_change"}),
    ({"type": "LogoDisplay", "always_show": True}, {"channel_change", "during_show", "typing", "volume"}),
    ({"type": "VolumeDisplay"}, {"volume"}),
])
def test_moments(item, moments):
    assert moments_for(parse_osd_config([item])[0]) == moments


def test_preview_keeps_only_the_items_for_its_moment(tmp_path):
    path = tmp_path / "preview.json"
    preview = PreviewFile(path)
    save(path, {"expires_at": NOW + 5, "moment": "volume", "items": [{}, {"type": "LogoDisplay"}]})
    assert preview.poll(NOW)
    assert [type(c) for c in preview.current.configs] == [VolumeDisplayConfig]
