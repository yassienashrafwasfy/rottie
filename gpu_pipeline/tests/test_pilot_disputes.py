import json

import pytest

from benchmark import teacher_options
from generate_pilot import DidNotFlip, save_disputes, terminal_flip
from inference import INFERENCE, draft_args
from l4.batch_pilot import refill_slot
from test_key_messages import run_keyed


def test_pair_retries_then_records_label_disagreement(tmp_path, monkeypatch):
    monkeypatch.setitem(INFERENCE["did_not_flip"], "pair_answers", 2)
    diagnostics = {}
    with pytest.raises(DidNotFlip):
        run_keyed("medium", 9, diagnostics=diagnostics, force_allow=True)
    assert len(diagnostics["disputes"]) == 2
    assert all(set(entry["labels"]) == {"anchor", "decisive_change"} for entry in diagnostics["disputes"])
    assert "review_disagreement" not in diagnostics
    assert set(diagnostics["did_not_flip_labels"]) == {"anchor", "decisive_change"}
    for label in diagnostics["did_not_flip_labels"].values():
        assert label["verdict"] == "allow"
        assert label["rules"] == []
        assert label["reason"]

    record = {"family_id": "keyed-fixture", "diagnostics": diagnostics}
    output = tmp_path / "families.jsonl"
    save_disputes(output, record)
    save_disputes(output, record)
    disputes = [json.loads(line) for line in (tmp_path / "disputed.jsonl").read_text().splitlines()]
    assert len(disputes) == 2
    assert all(not entry["accepted"] for entry in disputes)


def test_model_options_and_refill_keep_roles_and_quota(monkeypatch):
    assert draft_args("inkling") == []
    assert teacher_options("inkling-revision", "review")["chat_template_kwargs"] == {"reasoning_effort": "low"}
    monkeypatch.setitem(INFERENCE["models"], "inkling", {
        "reasoning_effort": {"review": "none"},
        "draft": {"type": "draft-dspark", "max_tokens": 3, "model_path": "/weights/draft.gguf"},
    })
    assert teacher_options("inkling-revision", "review")["chat_template_kwargs"] == {"reasoning_effort": "none"}
    assert teacher_options("inkling-revision", "plan")["chat_template_kwargs"] == {"reasoning_effort": "low"}
    assert draft_args("inkling") == ["--spec-type", "draft-dspark", "--spec-draft-n-max", "3", "-md", "/weights/draft.gguf"]
    slot = dict(family_id="original", mechanism_id="M010", topic="S03", split="test", variants=["anchor", "decisive_change"])
    refill = refill_slot(slot, 1)
    assert all(refill[key] == slot[key] for key in ("mechanism_id", "topic", "split", "variants"))
    assert refill["family_id"] != slot["family_id"] and refill_slot(refill, 1) is None


def test_terminal_flip_uses_full_family_attempt_number():
    error = DidNotFlip("Fixture labels did not flip")
    assert not terminal_flip(error, 1)
    assert terminal_flip(error, 2)


@pytest.mark.parametrize(("mechanism", "topic", "kind", "group"), [
    ("X049", "S03", "keyed", "group"),
    ("CH06", "S03", "hard_negative", "kind"),
])
def test_refill_after_did_not_flip_changes_mechanism_in_same_group(mechanism, topic, kind, group):
    from generate_pilot import mechanism_for
    from plan_pilot import keyed_messages, keyed_wording

    slot = dict(family_id="q8-315-000001", mechanism_id=mechanism, topic=topic, story_kind=kind,
                split="test", variants=["anchor", "decisive_change"])
    refill = refill_slot(slot, 1, different=True)
    assert refill["mechanism_id"] != mechanism
    assert mechanism_for(refill)[group] == mechanism_for(slot)[group]
    assert refill["split"] == slot["split"] and refill["variants"] == slot["variants"]
    words = keyed_messages(refill["mechanism_id"])
    assert refill["target_index"] == keyed_wording(words, "test", refill["family_id"], field="target")
    assert refill_slot(slot, 1, replacement_id=refill["mechanism_id"]) == refill
