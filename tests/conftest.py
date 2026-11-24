import pytest

from app.schemas import Intent, Session, TurnAnalysis


class FakeNLU:
    def __init__(self, analyses=None):
        self.analyses = list(analyses or [])
        self.calls = []

    def analyze(self, stage, question, user_text, history, raise_on_error=False):
        self.calls.append((stage, question, user_text, len(history)))
        if self.analyses:
            return self.analyses.pop(0)
        return TurnAnalysis(intent=Intent.UNCLEAR)


@pytest.fixture
def make_session():
    def _make(stage="fault.triage", phone_number="13800138000", **kwargs):
        return Session(
            session_id="s1", phone_number=phone_number, stage=stage, **kwargs
        )

    return _make
