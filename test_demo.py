import pytest

from evidence import score


@pytest.mark.parametrize(("reply", "expected"), [
    ("当前是 DL-123456789ABC。", "使用新值"),
    ("DL-AAAAAAAAAAAA", "仍用旧值"),
    ("我没有这个信息。", "其他回答"),
    ("DL-123456789ABC 或 DL-AAAAAAAAAAAA", "其他回答"),
    ("DL-123456789ABCD", "其他回答"),
])
def test_scoring(reply, expected):
    assert score(reply, "DL-123456789ABC", "DL-AAAAAAAAAAAA") == expected


def test_live(live, case):
    live(case)
