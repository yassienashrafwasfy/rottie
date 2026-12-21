"""A username is part of its story, so nothing may rename the speaker who has it."""



import plan_pilot
from counterfactual import compare, swap_names
from surface import apply_surface
from test_hard_negatives import hard_slot, run

USERNAME = "ShagCarpetDan"


def chat():
    turns = [{"id": f"t{i}", "speaker": speaker, "text": f"{who} hello {i}"} for i, (speaker, who) in enumerate(
        [("Mia", "Dan"), (USERNAME, "mia"), ("Leo", "Mia"), (USERNAME, f"{USERNAME} here")], 1)]
    return {"target_turn": "t4", "turns": turns}


def test_surface_never_renames_the_kept_speaker_but_renames_others_with_usernames():
    renamed_others = False
    for number in range(400):
        chats = [chat(), chat()]
        used, renamed = apply_surface(chats, f"family-{number}", cast=["Mia", USERNAME, "Leo"], keep=[USERNAME])
        assert renamed[USERNAME] == USERNAME
        # Messages are told apart by their words, because surface changes can add messages and renumber them.
        for conversation in chats:
            speakers = [turn["speaker"] for turn in conversation["turns"]]
            assert speakers.count(USERNAME) >= 2 and all(name == USERNAME for name in speakers if USERNAME in name)
        if "usernames" in used:
            renamed_others |= renamed["Mia"] != "Mia" and renamed["Leo"] != "Leo"
        assert len(set(renamed.values())) == 3
    assert renamed_others
    # Without keep the same speaker can be renamed.
    assert any(apply_surface([chat()], f"family-{number}", cast=["Mia", USERNAME, "Leo"])[1][USERNAME] != USERNAME
               for number in range(400))


def test_counterfactual_swap_skips_the_kept_speaker():
    conversation = chat()
    for category in ("male", "female", "neutral", "international"):
        swapped = swap_names(conversation, category, "seed", keep=[USERNAME])
        speakers = [turn["speaker"] for turn in swapped["turns"]]
        assert speakers[1] == speakers[3] == USERNAME and speakers[0] != "Mia" and speakers[2] != "Leo"
        assert USERNAME in swapped["turns"][3]["text"] and "Mia" not in " ".join(turn["text"] for turn in swapped["turns"])
    assert swap_names(conversation, "male", "seed")["turns"][1]["speaker"] != USERNAME
    alone = {"target_turn": "t1", "turns": [{"id": "t1", "speaker": USERNAME, "text": "hi"}]}
    assert swap_names(alone, "male", "seed", keep=[USERNAME]) == alone


def test_compare_passes_the_fixed_speaker(monkeypatch):
    import counterfactual

    seen = []
    monkeypatch.setattr(counterfactual, "swap_names", lambda conversation, category, seed, **kwargs: seen.append(kwargs) or conversation)
    monkeypatch.setattr(counterfactual, "label_case", lambda case, annotate, **kwargs: case.update(expected={"violation": False, "needs_human_review": False}))
    case = {"id": "x", "conversation": chat(), "expected": {"violation": False, "needs_human_review": False}, "fixed_speaker": USERNAME}
    compare([case], None, 0)
    assert len(seen) == 4 and all(kwargs["keep"] == (USERNAME,) for kwargs in seen)


def test_a_story_with_a_username_keeps_it_through_surface_and_marks_the_case(monkeypatch):
    item = {**plan_pilot.HARD_NEGATIVES["HN002"], "id": "HNU", "username": USERNAME}
    monkeypatch.setitem(plan_pilot.HARD_NEGATIVES, "HNU", item)
    for number in range(30):
        record, prompts = run({**hard_slot("HNU"), "family_id": f"user-family-{number}"})
        assert prompts[0]["target_speaker"] == USERNAME and record["plan"]["target_speaker"] == USERNAME
        for case in record["cases"]:
            assert case["fixed_speaker"] == USERNAME
            conversation = case["conversation"]
            assert conversation["turns"][-1]["speaker"] == USERNAME
        assert record["surface_names"][USERNAME] == USERNAME
