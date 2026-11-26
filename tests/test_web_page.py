"""演示页结构约定测试。

页面是单文件、零外部依赖的静态 HTML，由 FastAPI 直接返回，
因此这里只校验结构钩子和离线约束，不做浏览器渲染测试。
"""

import re
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "web" / "index.html"


def read_page() -> str:
    return PAGE.read_text(encoding="utf-8")


def test_page_keeps_required_dom_hooks():
    text = read_page()
    for hook in (
        'id="messages"',
        'id="input"',
        'id="form"',
        'id="send"',
        'id="reset"',
        'id="quick"',
        'aria-live="polite"',
    ):
        assert hook in text, f"missing DOM hook: {hook}"


def test_page_has_reset_and_status_copy():
    text = read_page()
    assert "重新开始" in text
    assert "奥克斯空调客服" in text
    assert "在线" in text


def test_page_has_no_external_assets():
    text = read_page()
    assert not re.search(r'(src|href)\s*=\s*["\']https?://', text)
    assert "<script src=" not in text
    assert "<link " not in text
