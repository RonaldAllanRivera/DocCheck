"""Scripted provider for tests: answers with the response text it was given."""

from collections.abc import Sequence

from app.ai.base import parse_answers
from app.models import RawAnswer
from app.rules import Rule


class FakeProvider:
    def __init__(self, response_text: str, model: str = "fake-model") -> None:
        self.model = model
        self._response_text = response_text

    def check(self, document_text: str, rules: Sequence[Rule]) -> list[RawAnswer]:
        return parse_answers(self._response_text)
