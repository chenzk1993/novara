WELCOME = "请问空调出现了什么问题呢，您可以说制冷效果差、不开机、内机或外机漏水等"

ASK_FILTER = "请问您最近 1 到 2 个月内过滤网清洗过吗？"
ASK_COOL = "空调有调整到制冷模式，温度 16℃，且高风速或强力风吗？"
ASK_WINDOWS = "请问调试的时候您家的门窗是不是紧闭状态？"

ADVICE_FILTER = "你先清洗一下空调过滤网，如果效果还是不好，再致电我们维修，您看可以吗？"
ADVICE_COOL = "你先调整一下空调的模式、温度和风速并观察一段时间，如果效果还是不好，再致电我们维修，您看可以吗？"
ADVICE_WINDOWS = "请您紧闭门窗观察使用一段时间，如果效果还是不好，再致电我们维修，您看可以吗？"

REPORT = "非常抱歉给您添麻烦了，我帮您安排售后处理，请问您贵姓？"
ENDING_SELF = "好的，如果还有其他问题，请您再次致电，感谢您的来电，祝您生活愉快，再见！"


def clarify(question: str) -> str:
    return f"麻烦确认下，{question}"


def soothe(question: str) -> str:
    return f"非常理解您的心情，还请配合确认一下，{question}"


def address_missing_detail(prefix: str) -> str:
    return f"请问您是在{prefix}具体哪个小区或道路？"


def address_missing_town(prefix: str) -> str:
    return f"请问您提供的这个地址属于{prefix}的哪一个街道或哪一个镇呢？"


def address_missing_county(prefix: str) -> str:
    return f"请问您提供的这个地址属于{prefix}的哪个区或哪个县呢？"


def address_missing_region() -> str:
    return "请问您提供的这个地址是属于哪个省、市、区、街道的呢？"


ASK_NAME = "请问您贵姓？"
ASK_NUMBER = "麻烦您完整的说下联系人的 11 位手机号码"
ASK_ADDRESS = "嗯，好的，麻烦您说下完整的维修地址，包含省、市、区、乡镇 / 街道、小区 / 道路等详细信息"
ASK_CHANNEL = "请问一下您当时是通过什么渠道购买的呢？如淘宝、京东、抖音、拼多多、苏宁、奥克斯线下门店等"
ASK_MODEL = "好的，空调是挂机、柜机，中央空调还是空气源热泵呢？"
MODEL_SCIENCE = "跟您简单区分一下：挂机是挂墙上的室内机；柜机是落地立式空调；中央空调是一拖多隐藏吊顶安装；空气源热泵一般用于全屋采暖、热水，您看是哪一种？"
TRANSFER_HUMAN = "不好意思，我没能准确理解您说的内容，现在帮您转接人工客服处理，请您稍等。"
ENDING_DONE = "您的工单已登记，请保持电话畅通，服务人员会在 24 小时内与您联系。同时提醒下您哦，空调包修时间详见保修卡，超过包修时间或非产品质量造成的问题可能会涉及收费，建议您搜索奥克斯官方服务小程序了解详情。感谢您的来电，祝您生活愉快，再见！"


def confirm_number(phone: str) -> str:
    return f"请问后续是联系您本次的来电号码 {phone} 吗？"


def confirm_address(address_text: str) -> str:
    return f"我跟您核对下地址：{address_text}，请问地址信息是否正确？"


def reprompt(label: str) -> str:
    return f"抱歉，我这边没有获取到完整信息，辛苦您重新说下{label}哈。"


def soothe_collect(label: str) -> str:
    return f"非常理解您着急的心情，还请您配合提供一下{label}，方便我们尽快安排师傅上门。"
