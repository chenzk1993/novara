def preprocess(text: str) -> str:
    text = (text or "").strip()
    if text.startswith("不好"):
        text = "不行" + text[2:]
    if text == "是":
        text = "是的"
    if text == "嗯":
        text = "嗯嗯"
    text = text.replace("智能", "制冷")
    text = text.replace("我们", "我门")
    return text
