from __future__ import annotations

from app.schemas import Address

MUNICIPALITIES = {"北京市", "上海市", "天津市", "重庆市"}
SPECIAL_CITIES = {
    "东莞市",
    "中山市",
    "儋州市",
    "嘉峪关市",
    "仙桃市",
    "潜江市",
    "天门市",
    "济源市",
}


def _has_value(address: Address, field: str) -> bool:
    return bool(getattr(address, field).strip())


def _required_fields(address: Address) -> tuple[str, ...]:
    if address.city in SPECIAL_CITIES:
        return ("province", "city", "town", "detail")
    return ("province", "city", "county", "town", "detail")


def is_complete(address: Address) -> bool:
    return all(_has_value(address, field) for field in _required_fields(address))


def _display_prefix(address: Address, include_town: bool = True) -> str:
    if address.province in MUNICIPALITIES:
        parts = [address.city, address.county]
    elif address.city in SPECIAL_CITIES:
        parts = [address.province, address.city]
    else:
        parts = [address.province, address.city, address.county]
    if include_town:
        parts.append(address.town)
    return "".join(part for part in parts if part.strip())


def format_address(address: Address) -> str:
    if address.province in MUNICIPALITIES:
        return f"{address.city}{address.county}{address.town}{address.detail}"
    if address.city in SPECIAL_CITIES:
        return f"{address.province}{address.city}{address.town}{address.detail}"
    return (
        f"{address.province}{address.city}{address.county}"
        f"{address.town}{address.detail}"
    )


def ask_for_missing(address: Address) -> str:
    missing = [
        field
        for field in _required_fields(address)
        if not _has_value(address, field)
    ]
    if not missing:
        return ""
    if not _has_value(address, "detail"):
        prefix = _display_prefix(address, include_town=True)
        return f"请问您是在{prefix}具体哪个小区或道路？"
    if "province" in missing or "city" in missing:
        return f"请问您提供的这个地址{address.detail}是属于哪个省、市、区、街道的呢？"
    if "county" in missing:
        prefix = _display_prefix(address, include_town=False)
        return f"请问您提供的这个地址{address.detail}是属于{prefix}的哪个区或哪个县呢？"
    prefix = _display_prefix(address, include_town=False)
    return (
        f"请问您提供的这个地址{address.detail}是属于{prefix}"
        "的哪一个街道或哪一个镇呢？"
    )
