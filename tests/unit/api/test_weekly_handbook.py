"""Checks the Herald's sixteen-week lesson rotation and macro library in
``sidequest_api.domain.weekly.handbook``: every lesson has a well-formed quiz with a valid answer, and the
macro library covers every class with the exact class name the Herald's schema expects.
"""

from __future__ import annotations

import pytest

from sidequest_api.domain.weekly.handbook import LESSONS, MACROS
from sidequest_api.domain.weekly.schemas import Lesson, Macro, Quiz

WOW_CLASSES = {
    "Warrior",
    "Paladin",
    "Hunter",
    "Rogue",
    "Priest",
    "Shaman",
    "Mage",
    "Warlock",
    "Druid",
}


def test_sixteen_weeks_of_lessons() -> None:
    assert len(LESSONS) == 16


@pytest.mark.parametrize("week", range(len(LESSONS)), ids=lambda week: LESSONS[week][0].title)
def test_each_lesson_pairs_with_a_valid_quiz(week: int) -> None:
    lesson, quiz, correct = LESSONS[week]
    assert isinstance(lesson, Lesson)
    assert isinstance(quiz, Quiz)
    assert lesson.title
    assert lesson.body
    assert lesson.tip
    assert quiz.question
    assert len(quiz.choices) == 3
    assert len(quiz.choices) == len({choice.strip().lower() for choice in quiz.choices})
    assert 0 <= correct < len(quiz.choices)


def test_lesson_titles_are_unique() -> None:
    titles = [lesson.title for lesson, _quiz, _correct in LESSONS]
    assert len(titles) == len(set(titles))


def test_macros_cover_general_and_every_class() -> None:
    present = {macro.wow_class for macro in MACROS}
    assert present == {"General"} | WOW_CLASSES


def test_every_macro_is_well_formed() -> None:
    for macro in MACROS:
        assert isinstance(macro, Macro)
        assert macro.wow_class == "General" or macro.wow_class in WOW_CLASSES
        assert macro.title
        assert macro.code.strip().startswith("/")
        assert macro.detail


def test_general_macros_come_first() -> None:
    """The library leads with macros anyone can use, beginners first, before any per-class entries."""
    class_seen = False
    for macro in MACROS:
        if macro.wow_class != "General":
            class_seen = True
        else:
            assert not class_seen, "A 'General' macro appears after a class-specific one"


def test_each_class_has_a_mouseover_example() -> None:
    """Every class gets at least one macro using the mouseover target syntax, as assigned."""
    for wow_class in WOW_CLASSES:
        class_macros = [macro for macro in MACROS if macro.wow_class == wow_class]
        assert class_macros, f"No macros for {wow_class}"
        assert any("mouseover" in macro.code for macro in class_macros), f"{wow_class} has no mouseover macro example"
