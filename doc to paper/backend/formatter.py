"""MCQ formatting logic."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .extractor import ExtractedQuestion


@dataclass(frozen=True)
class FormattedQuestion:
    """A question transformed into the required MCQ structure."""

    index: int
    question_text: str

    def as_plain_text(self) -> str:
        return (
            "Question\n\n"
            f"{self.question_text}\n\n"
            "Type multiple_choice\n\n"
            "Option incorrect\n"
            "Option correct\n"
            "Option incorrect\n"
            "Option incorrect\n\n"
            "Solution\n\n"
            "Marks 4"
        )


def format_questions(questions: Iterable[ExtractedQuestion]) -> list[FormattedQuestion]:
    """Convert extracted questions into the exact required MCQ block format."""

    formatted: list[FormattedQuestion] = []
    for question in questions:
        text = question.text.strip()
        if text:
            formatted.append(
                FormattedQuestion(index=len(formatted) + 1, question_text=text)
            )
    return formatted

