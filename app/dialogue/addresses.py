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


def is_complete(address: Address) -> bool:
    return all(
        [
            address.province,
            address.city,
            address.county,
            address.town,
            address.detail,
        ]
    )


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
    if not address.detail:
        prefix = f"{address.province}{address.city}{address.county}{address.town}"
        return f"请问您是在{prefix}具体哪个小区或道路？"
    prefix = f"{address.province}{address.city}{address.county}"
    if not prefix:
        return f"请问您提供的这个地址{address.detail}是属于哪个省、市、区、街道的呢？"
    return (
        f"请问您提供的这个地址{address.detail}是属于{prefix}"
        "的哪一个街道或哪一个镇呢？"
    )
