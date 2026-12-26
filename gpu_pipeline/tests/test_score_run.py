import json

from score_run import flips, grade, score, variety
from test_key_messages import run_keyed


def test_score_and_blind_review(tmp_path):
    record, _, _, _ = run_keyed("short", 5)
    failed = {"family_id": "failed-fixture", "attempts": {"plan": 2}, "failure": "CheckError",
              "failure_reason": "plan: Fixture failure", "failure_reasons": {"plan: Fixture failure": 2}}
    (tmp_path / "families.jsonl").write_text("\n".join(map(json.dumps, (record, failed))) + "\n")
    report = "\n".join(score(tmp_path))
    assert "Accepted stories: 1/2 (50.0%)" in report
    assert "plan: Fixture failure ×2" in report
    assert "pairs citing their mechanism rule: 1/1 (100.0%)" in report
    assert "GPU seconds per accepted story: unavailable." in report
    assert "Key wording use M010:" in report
    assert "question marks" in report
    key = json.loads((tmp_path / "key.json").read_text())
    sheet = (tmp_path / "blind.md").read_text()
    for random_id, item in key.items():
        assert random_id in sheet
        assert item["case_id"] not in sheet
        assert item["assessment"]["reasoning"] not in sheet
    random_id, expected = next((i, row) for i, row in key.items() if row["verdict"] != "review")
    answers = {random_id: {"verdict": "review", "rule": None, "fits_brief": False, "natural": 2, "note": "Test note"}}
    disagreement = "\n".join(grade(key, answers))
    assert "95% Wilson interval" in disagreement and "Verdict: 0/1" in disagreement
    assert expected["chat"][-1] in disagreement and "Test note" in disagreement
    assert "Existing blind.md and key.json retained." in "\n".join(score(tmp_path))
    assert flips([{**record, "mechanism_id": "M074"}]) == (0, 1)
    assert "Near-duplicate family pairs: 1" in next(variety([record, {**record, "family_id": "other"}]))
