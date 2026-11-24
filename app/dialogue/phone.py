from __future__ import annotations

import re
import unicodedata

_DIGITS = {
    "零": "0",
    "〇": "0",
    "一": "1",
    "二": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
    "幺": "1",
}


def normalize_phone(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text or "")
    converted = "".join(_DIGITS.get(ch, ch) for ch in normalized)
    digits = re.sub(r"\D", "", converted)
    for prefix in ("0086", "86"):
        if digits.startswith(prefix) and len(digits) - len(prefix) == 11:
            digits = digits[len(prefix) :]
            break
    return digits


def is_valid_mobile(number: str) -> bool:
    return re.fullmatch(r"1[3-9]\d{9}", number or "") is not None


def extract_valid_mobile(text: str) -> str:
    number = normalize_phone(text)
    return number if is_valid_mobile(number) else ""
