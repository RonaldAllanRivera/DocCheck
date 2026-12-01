"""The AI provider contract shared by the real and the fake provider."""

from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel, ValidationError

from app.models import RawAnswer
from app.rules import Rule


class AIProviderError(Exception):
    """The AI call failed or returned something unusable.

    Messages never contain document text, so they are safe to log.
    """


class AIProvider(Protocol):
    model: str

    def check(self, document_text: str, rules: Sequence[Rule]) -> list[RawAnswer]:
        """Return the AI's raw answers. Raise AIProviderError on any failure."""
        ...


class _Answers(BaseModel):
    answers: list[RawAnswer]


def parse_answers(text: str) -> list[RawAnswer]:
    try:
        return _Answers.model_validate_json(text).answers
    except ValidationError:
        # "from None": Pydantic's message repeats the input, which can quote the document.
        raise AIProviderError("The AI response was not valid answers JSON.") from None
