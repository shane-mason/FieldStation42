from unittest.mock import patch

import pytest

pytest.importorskip("tkinter")
pytest.importorskip("PIL")

from fs42.guide_tk import GuideWindowConf  # noqa: E402


def _conf(server_conf):
    with patch("fs42.guide_tk.StationManager") as sm:
        sm.return_value.server_conf = server_conf
        return GuideWindowConf()


def test_follows_main_config_when_normalization_is_off():
    assert _conf({"normalize_titles": False}).normalize_titles is False


def test_defaults_to_normalizing_when_main_config_is_silent():
    assert _conf({}).normalize_titles is True


def test_guide_config_still_overrides_main_config():
    conf = _conf({"normalize_titles": False})
    conf.merge_config({"normalize_titles": True})
    assert conf.normalize_titles is True
