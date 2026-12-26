from benchmark import EVIDENCE_GUIDANCE, annotation_messages
from evidence_relabel import request
from evidence_score import metrics, score
from offline import fixture_cases


def test_v3_annotation_and_relabel_share_evidence_guidance():
    case = fixture_cases()[0]
    conversation = case["conversation"]
    policy = conversation["policy"]
    v3 = annotation_messages(policy, "{}", version=3)
    v2 = annotation_messages(policy, "{}")
    relabel, _, _ = request(conversation, case["expected"], None)

    assert v3[0]["content"].count(EVIDENCE_GUIDANCE) == 1
    assert relabel[0]["content"].count(EVIDENCE_GUIDANCE) == 1
    assert EVIDENCE_GUIDANCE not in v2[0]["content"]


def test_evidence_breakdowns_use_gold_verdict_and_keep_families_together():
    a = {"id": "a-anchor", "expected": {"violation": False, "evidence_turns": ["t1", "t2"]}}
    removal = {"id": "a-evidence_removal", "expected": {"violation": None, "evidence_turns": ["t3"]}}
    c = {"id": "c-anchor", "expected": {"violation": True, "evidence_turns": ["t2"]}}
    families = [{"family_id": "a", "cases": [a, {}, {}, removal]}, {"family_id": "c", "cases": [c]}]
    gold = {"labels": [
        {"fid": "a", "v": "anchor", "verdict": "allow", "ev": [["t1", "innocence"]]},
        {"fid": "a", "v": "evremoval", "verdict": "review", "ev": [["t3", "context"]]},
        {"fid": "c", "v": "anchor", "verdict": "allow", "ev": []},
    ]}
    patch = {"case_id": a["id"], "scope": "base",
             "expected": {**a["expected"], "evidence_turns": ["t1"]}}
    result = score(gold, families, [patch, {**patch, "scope": "opposing"}])

    assert result["patched_only"] == metrics((1, 1, 1))
    assert score(gold, families)["patched_only"] == metrics((0, 0, 0))
    assert result["by_verdict"] == {
        "allow": metrics((1, 2, 1)), "review": metrics((1, 1, 1)), "flag": metrics((0, 0, 0)),
    }
    assert result["dev"] == metrics((0, 1, 0))
    assert result["holdout"] == metrics((2, 2, 2))
    assert result["turn"] == metrics((2, 3, 2))
    assert result["passed"]
