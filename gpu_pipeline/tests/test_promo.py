import json

import pytest

import check_promo

SITUATIONS = check_promo.CONFIG / "promo_situations.json"


def items():
    return json.loads(SITUATIONS.read_text(encoding="utf-8"))["items"]


def test_promo_files_are_valid_and_cover_the_plan():
    assert check_promo.validate() == ([], [])


@pytest.mark.parametrize("text,problem", [
    ("join at t.me/private", "reserved domain"),
    ("this is PP-03 btw", "metadata"),
    ("saw it at school", "minor"),
])
def test_bad_chat_text_is_reported(text, problem):
    item = items()[0]
    item["harmful_keys"][0][0][1] = text
    assert any(problem in error for error in check_promo.check_situations([item]))


def test_roles_must_match_between_sides():
    item = items()[0]
    item["harmful_keys"][0][0][0] = "R"
    assert any("roles differ" in error for error in check_promo.check_situations([item]))


def test_shared_loader_rejects_an_unknown_rule(tmp_path):
    data = json.loads(SITUATIONS.read_text(encoding="utf-8"))
    data["items"][0]["rule"] = "no_such_rule"
    path = tmp_path / "promo.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="rule"):
        check_promo.load_through_project(path)


def test_missing_coverage_is_listed():
    assert "PP-01 has 0" in check_promo.coverage([], {})
