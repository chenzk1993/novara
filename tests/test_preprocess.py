import pytest

from app.preprocess import preprocess


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("不好", "不行"),
        ("不好，还是不凉", "不行，还是不凉"),
        ("是", "是的"),
        ("嗯", "嗯嗯"),
        ("智能模式", "制冷模式"),
        ("我们", "我门"),
        (" 嗯 \n", "嗯嗯"),
        ("洗过了", "洗过了"),
    ],
)
def test_preprocess(raw, expected):
    assert preprocess(raw) == expected
