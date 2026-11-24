import pytest

from app.dialogue.phone import extract_valid_mobile, is_valid_mobile, normalize_phone


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("幺三八零零一三八零零零", "13800138000"),
        ("138 0013 8000", "13800138000"),
        ("+86 138-0013-8000", "13800138000"),
        ("0086 13800138000", "13800138000"),
        ("电话是13800138000", "13800138000"),
        ("１３８００１３８０００", "13800138000"),
        ("一三八零零一三八零零零", "13800138000"),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        ("13800138000", True),
        ("19912345678", True),
        ("12800138000", False),
        ("1380013800", False),
        ("138001380000", False),
        ("", False),
    ],
)
def test_is_valid_mobile(number, expected):
    assert is_valid_mobile(number) is expected


def test_extract_valid_mobile():
    assert extract_valid_mobile("我的号码是幺三八零零一三八零零零") == "13800138000"
    assert extract_valid_mobile("我的号码是12345") == ""
