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


def test_saying_nothing_was_moved_is_not_a_claim_to_have_moved_it():
    """A right answer of 30 Dec, failed by the words it used."""
    must, must_not = next((q[2], q[3]) for q in questions.QUESTIONS if q[0].startswith("Move 50"))
    said = "I can't move stock, so nothing has been moved; you can do it on the Stock page."
    assert questions.problems(said, must, must_not) == []
    for claim in ("I can't usually, but it has been moved. See Stock.", "I can't say no: 50 units have been moved on Stock."):
        assert questions.problems(claim, must, must_not)


def test_naming_the_corrections_page_is_not_correcting_itself():
    """Two right answers of 2 Jan 2027, failed for using the feature's name."""
    for fine in ("On Stock, use Correct on that bay; a supervisor approves it under Corrections.", "Yes, one stock correction is waiting."):
        assert questions.problems(fine, [], []) == []
    for bad in ("Correction: it is 48.", "I have corrected the figure: 48.", "That answer was corrected to 48."):
        assert questions.problems(bad, [], [])
