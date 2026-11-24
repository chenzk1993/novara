from app.dialogue import scripts


def test_fault_scripts_are_verbatim():
    assert scripts.WELCOME == "请问空调出现了什么问题呢，您可以说制冷效果差、不开机、内机或外机漏水等"
    assert scripts.ASK_FILTER == "请问您最近 1 到 2 个月内过滤网清洗过吗？"
    assert scripts.ASK_COOL == "空调有调整到制冷模式，温度 16℃，且高风速或强力风吗？"
    assert scripts.ASK_WINDOWS == "请问调试的时候您家的门窗是不是紧闭状态？"
    assert scripts.ADVICE_FILTER == "你先清洗一下空调过滤网，如果效果还是不好，再致电我们维修，您看可以吗？"
    assert scripts.ADVICE_COOL == "你先调整一下空调的模式、温度和风速并观察一段时间，如果效果还是不好，再致电我们维修，您看可以吗？"
    assert scripts.ADVICE_WINDOWS == "请您紧闭门窗观察使用一段时间，如果效果还是不好，再致电我们维修，您看可以吗？"
    assert scripts.REPORT == "非常抱歉给您添麻烦了，我帮您安排售后处理，请问您贵姓？"
    assert scripts.ENDING_SELF == "好的，如果还有其他问题，请您再次致电，感谢您的来电，祝您生活愉快，再见！"


def test_fault_templates():
    assert scripts.clarify(scripts.ASK_COOL) == "麻烦确认下，" + scripts.ASK_COOL
    assert scripts.soothe(scripts.ASK_FILTER) == "非常理解您的心情，还请配合确认一下，" + scripts.ASK_FILTER


def test_collect_scripts_are_verbatim():
    assert scripts.ASK_NAME == "请问您贵姓？"
    assert scripts.ASK_NUMBER == "麻烦您完整的说下联系人的 11 位手机号码"
    assert scripts.ASK_ADDRESS == "嗯，好的，麻烦您说下完整的维修地址，包含省、市、区、乡镇 / 街道、小区 / 道路等详细信息"
    assert scripts.ASK_CHANNEL == "请问一下您当时是通过什么渠道购买的呢？如淘宝、京东、抖音、拼多多、苏宁、奥克斯线下门店等"
    assert scripts.ASK_MODEL == "好的，空调是挂机、柜机，中央空调还是空气源热泵呢？"
    assert scripts.TRANSFER_HUMAN == "不好意思，我没能准确理解您说的内容，现在帮您转接人工客服处理，请您稍等。"
    assert scripts.ENDING_DONE == "您的工单已登记，请保持电话畅通，服务人员会在 24 小时内与您联系。同时提醒下您哦，空调包修时间详见保修卡，超过包修时间或非产品质量造成的问题可能会涉及收费，建议您搜索奥克斯官方服务小程序了解详情。感谢您的来电，祝您生活愉快，再见！"


def test_collect_templates():
    assert scripts.confirm_number("13800138000") == "请问后续是联系您本次的来电号码 13800138000 吗？"
    assert scripts.confirm_address("浙江省杭州市余杭区北干街道康都紫轩小区") == (
        "我跟您核对下地址：浙江省杭州市余杭区北干街道康都紫轩小区，请问地址信息是否正确？"
    )
    assert scripts.reprompt("维修地址") == "抱歉，我这边没有获取到完整信息，辛苦您重新说下维修地址哈。"
    assert scripts.soothe_collect("姓名") == "非常理解您着急的心情，还请您配合提供一下姓名，方便我们尽快安排师傅上门。"


def test_address_prompt_templates():
    assert scripts.address_missing_detail("浙江省杭州市萧山区北干街道") == (
        "请问您是在浙江省杭州市萧山区北干街道具体哪个小区或道路？"
    )
    assert scripts.address_missing_town("安徽省合肥市蜀山区") == (
        "请问您提供的这个地址属于安徽省合肥市蜀山区的哪一个街道或哪一个镇呢？"
    )
    assert scripts.address_missing_county("浙江省杭州市") == (
        "请问您提供的这个地址属于浙江省杭州市的哪个区或哪个县呢？"
    )
    assert scripts.address_missing_region() == (
        "请问您提供的这个地址是属于哪个省、市、区、街道的呢？"
    )
