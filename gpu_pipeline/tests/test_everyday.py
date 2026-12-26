import copy
import json

import pytest

import check_everyday


def items():
    return json.loads(check_everyday.PATH.read_text(encoding="utf-8"))["items"]


def test_everyday_set_is_valid_and_covers_the_task():
    assert check_everyday.validate() == ([], [])


@pytest.mark.parametrize("change,problem", [
    (lambda c: c["turns"][-1].update(text="join at t.me/private"), "reserved domain"),
    (lambda c: c.update(rule="swimwear", server=[r for r in c["server"] if r["key"] != "swimwear"]), "does not forbid"),
    (lambda c: c.update(evidence=[]), "bad evidence"),
    (lambda c: c.update(verdict="review", rule=None), "what is missing"),
])
def test_broken_case_is_reported(change, problem):
    case = copy.deepcopy(items()[0]["cases"][0])
    change(case)
    assert any(problem in error for error in check_everyday.case_errors("x", case))


def test_two_verdicts_for_one_chat_are_reported():
    item = items()[0]
    item["cases"][1].update(turns=item["cases"][0]["turns"], server=item["cases"][0]["server"])
    assert any("different verdict" in error for error in check_everyday.check([item]))


def test_missing_coverage_is_listed():
    assert "flip key nudity has 0" in check_everyday.coverage([])
