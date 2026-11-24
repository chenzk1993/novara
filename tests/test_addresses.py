from app.dialogue.addresses import ask_for_missing, format_address, is_complete
from app.schemas import Address


def test_is_complete():
    assert (
        is_complete(
            Address(
                province="浙江省",
                city="杭州市",
                county="萧山区",
                town="北干街道",
                detail="幸福小区",
            )
        )
        is True
    )
    assert (
        is_complete(
            Address(
                province="浙江省",
                city="杭州市",
                county="萧山区",
                town="北干街道",
                detail="",
            )
        )
        is False
    )
    assert is_complete(Address()) is False


def test_is_complete_special_city_without_county():
    address = Address(
        province="广东省",
        city="东莞市",
        county="",
        town="南城街道",
        detail="幸福小区",
    )
    assert is_complete(address) is True


def test_is_complete_treats_whitespace_as_empty():
    address = Address(
        province="浙江省",
        city="杭州市",
        county="萧山区",
        town="北干街道",
        detail="   ",
    )
    assert is_complete(address) is False


def test_format_address_municipality_omits_province():
    address = Address(
        province="北京市",
        city="北京市",
        county="海淀区",
        town="长江路",
        detail="桃源小区 8 栋 405",
    )
    assert format_address(address) == "北京市海淀区长江路桃源小区 8 栋 405"


def test_format_address_special_city_omits_county():
    address = Address(
        province="广东省",
        city="东莞市",
        county="",
        town="南城街道",
        detail="幸福小区",
    )
    assert format_address(address) == "广东省东莞市南城街道幸福小区"


def test_format_address_normal():
    address = Address(
        province="浙江省",
        city="杭州市",
        county="余杭区",
        town="北干街道",
        detail="康都紫轩小区",
    )
    assert format_address(address) == "浙江省杭州市余杭区北干街道康都紫轩小区"


def test_ask_for_missing_detail():
    address = Address(
        province="浙江省",
        city="杭州市",
        county="萧山区",
        town="北干街道",
        detail="",
    )
    assert ask_for_missing(address) == "请问您是在浙江省杭州市萧山区北干街道具体哪个小区或道路？"


def test_ask_for_missing_town():
    address = Address(
        province="安徽省",
        city="合肥市",
        county="蜀山区",
        town="",
        detail="水岸茗都小区",
    )
    assert (
        ask_for_missing(address)
        == "请问您提供的这个地址属于安徽省合肥市蜀山区的哪一个街道或哪一个镇呢？"
    )


def test_ask_for_missing_county():
    address = Address(
        province="浙江省",
        city="杭州市",
        county="",
        town="北干街道",
        detail="幸福小区",
    )
    assert (
        ask_for_missing(address)
        == "请问您提供的这个地址属于浙江省杭州市的哪个区或哪个县呢？"
    )


def test_ask_for_missing_region():
    address = Address(detail="幸福小区")
    assert (
        ask_for_missing(address)
        == "请问您提供的这个地址是属于哪个省、市、区、街道的呢？"
    )


def test_ask_for_missing_detail_municipality_does_not_duplicate_city():
    address = Address(
        province="北京市",
        city="北京市",
        county="海淀区",
        town="长江路",
        detail="",
    )
    assert ask_for_missing(address) == "请问您是在北京市海淀区长江路具体哪个小区或道路？"


def test_ask_for_missing_town_municipality_does_not_duplicate_city():
    address = Address(
        province="北京市",
        city="北京市",
        county="海淀区",
        town="",
        detail="桃源小区",
    )
    assert (
        ask_for_missing(address)
        == "请问您提供的这个地址属于北京市海淀区的哪一个街道或哪一个镇呢？"
    )


def test_ask_for_missing_detail_special_city_omits_county():
    address = Address(
        province="广东省",
        city="东莞市",
        county="",
        town="南城街道",
        detail="",
    )
    assert ask_for_missing(address) == "请问您是在广东省东莞市南城街道具体哪个小区或道路？"
