"""
Running
-------
    python3 -m unittest test.test_repeat_marathon -v
"""

import unittest

from fs42.sequence_api import SequenceAPI
from test.test_increment_fill import _build, _entry, _SequenceDB


def _slot(count, m_type=None, **extra):
    marathon = {"chance": 1.0, "count": count}
    if m_type:
        marathon["type"] = m_type
    return {"tags": "cartoons", "marathon": marathon, **extra}


class TestRepeatMarathon(unittest.TestCase):
    def test_repeat_plays_one_title_count_times(self):
        entries = [_entry(n, 22) for n in "ABC"]
        blocks = _build(entries, _slot(3, "repeat"), hours=1.5)
        self.assertEqual([b.title for b in blocks], ["A", "A", "A"])

    def test_standard_picks_a_new_title_each_play(self):
        entries = [_entry(n, 22) for n in "ABC"]
        blocks = _build(entries, _slot(3), hours=1.5)
        self.assertEqual([b.title for b in blocks], ["A", "B", "C"])

    def test_short_content_top_up_repeats_the_same_title(self):
        entries = [_entry("A", 11), _entry("C", 10.5)]
        blocks = _build(entries, _slot(2, "repeat"), hours=1)
        self.assertEqual([b.title for b in blocks], ["A", "A", "A", "A"])

    def test_next_marathon_picks_a_fresh_title(self):
        entries = [_entry(n, 22) for n in "ABC"]
        blocks = _build(entries, _slot(2, "repeat"), hours=2)
        self.assertEqual([b.title for b in blocks], ["A", "A", "B", "B"])


class TestRepeatMarathonSequence(_SequenceDB):
    def test_sequence_advances_once(self):
        eps = [_entry(f"ep{i}", 22) for i in range(3)]
        self._put("cartoons", eps)
        blocks = _build(eps, _slot(3, "repeat", sequence="seq"), hours=1.5)
        self.assertEqual([b.title for b in blocks], ["ep0", "ep0", "ep0"])
        nxt = SequenceAPI.peek_next_in_sequence({"network_name": "stn"}, "seq", "cartoons")
        self.assertEqual(nxt.fpath, eps[1].path)


if __name__ == "__main__":
    unittest.main()
