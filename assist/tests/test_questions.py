"""The question test costs money to run, so its own judgement is checked here."""
import pytest

import questions


@pytest.mark.parametrize("question, roles, must, must_not, good, wrong", questions.QUESTIONS)
def test_a_good_answer_passes_and_a_wrong_one_fails(question, roles, must, must_not, good, wrong):
    assert questions.problems(good, must, must_not) == []
    assert questions.problems(wrong, must, must_not)


def test_no_answer_may_ramble_or_mention_a_draft_nobody_saw():
    assert questions.problems("The code I gave as an example does not exist.", [], [])
    assert questions.problems("word " * 76, [], []) == ["76 words"]
