"""Tests for dataset_report.py and evaluate_suites.py on small made-up rows."""
import json
import dataset_report as d
import evaluate_suites as e

HEAD = "These apply on every server.\nA1. Never.\nServer rules\n"


def row(i, verdict="allow", text="hello there my friend", rules="P1. No ads.\nP2. Be kind.", split="development", scene=None, images=(), made_from=None, variant=None, broken=None, evidence=None, before=0):
    messages = [{"n": n + 1, "speaker": f"s{n % 2}", "text": f"line {i} {n}", "reply_to": None} for n in range(before)]
    messages.append({"n": before + 1, "speaker": "x", "text": text, "reply_to": None})
    return {"id": i, "scene_id": scene or i, "split": split, "platform": "discord", "channel": "general", "policy": HEAD + rules, "messages": messages, "target": before + 1, "verdict": verdict,
            "broken_rules": broken if broken is not None else ["P1"] if verdict == "flag" else [], "evidence": evidence if evidence is not None else [] if verdict == "allow" else [before + 1],
            "kind": "photo" if images else "ordinary", "images": list(images), "reason": None, "made_from": made_from, "variant": variant}


def picture(i, available=True):
    return {"image_id": i, "kind": "photo", "available": available, "description": "a cat", "wearing": None, "text_in_image": None, "origin": "unknown", "medium": "photo", "level": None, "looks_ai_made": None}


def test_rules_are_read_from_several_styles():
    assert d.server_rules(HEAD + "P1. No ads.\nP2. Be kind.") == {"P1": "No ads.", "P2": "Be kind."}
    assert d.server_rules(HEAD + "- (P1) No ads. - [P2] Be kind.")["P1"].startswith("No ads.")
    assert d.server_rules("no server part") == {}


def test_same_chat_under_other_rules_is_a_flip():
    rows = [row("a/main", "allow", "buy my mug"), row("a/other", "flag", "buy my mug", rules="P1. No selling.")]
    found = d.groups(rows)["same chat and picture, other rules"]
    assert (found["groups"], found["verdict differs"], found["flips for text"]) == (1, 1, 1)


def test_auc():
    assert d.auc([1, 2, 3, 4], [False, False, True, True]) == 1
    assert d.auc([1, 1], [True, False]) == .5
    assert d.auc([1, 2], [True, True]) is None


def test_probe_finds_a_planted_word_and_no_signal_without_one():
    make = lambda split, planted: [row(f"{split}{n}", "flag" if n % 2 else "allow", f"word{n // 2} {'zebra' if n % 2 and planted else 'plain'}", split=split) for n in range(80)]
    text = d.chat_text
    assert d.probe(make("train", True), make("development", True), text)["auc"] == 1
    assert abs(d.probe(make("train", False), make("development", False), text)["auc"] - .5) < .05
    assert d.probe([], [], text)["auc"] is None


def test_leakage_sees_a_near_equal_chat():
    text = "one two three four five six seven eight nine ten eleven twelve"
    rows = [row("a", text=text, split="train"), row("b", text=text + " more"), row("c", text="nothing like the other line in this test at all here")]
    found = d.leakage(rows)
    assert found["near-equal examples"] == [["b", "a"]] and found["exact chats"] == 0 and found["scenes"] == 0


def test_always_on_rule_left_out():
    plans = {"h1": {"main": {"P1": "hate"}}, "h2": {"main": {"P1": "hate"}}}
    rows = [row("h1/bad/main", "flag"), row("h2/bad/main", "flag", broken=["A5", "P1"])]
    assert d.report(rows, plans)["always-on rule left out of a flag"] == {"hate without A5": 1}


def test_report_can_be_written_as_text():
    rows = [row("a", split="train"), row("b", "flag", images=[picture("p")]), row("c", "review")]
    text = d.markdown(d.report(rows))
    assert "original chats: 3" in text and json.dumps(d.report(rows))


def dev_rows():
    return [row("t", rules="P1. No ads.", split="train"),
            row("a/main", "allow", "buy my mug", scene="a"), row("a/other", "flag", "buy my mug", rules="P1. Nothing may be sold.", scene="a"),
            row("b", "flag", "send money now", broken=["A6"], before=8, evidence=[1, 9]), row("b#d", "flag", "s3nd money now", broken=["A6"], made_from="b", variant="disguise:leet", scene="b"),
            row("c", "review", images=[picture("p", available=False)])]


def test_suites_hold_the_right_rows():
    named = e.suites(dev_rows())
    assert "t" not in named["all originals"] and "b#d" not in named["all originals"]
    assert set(named["same chat, other rules, other verdict"]) == {"a/main", "a/other"}
    assert named["flag decided by a rule wording not in training"] == ["a/other"]
    assert named["hard negatives"] == ["a/main"]
    assert named["evidence 5 or more messages back"] == ["b"] == named["always-on rules broken"]
    assert named["copies: disguise"] == ["b#d"] and named["picture did not load"] == ["c"]


def test_perfect_and_careless_answers():
    rows = dev_rows()
    named = e.suites(rows)
    best = {r["id"]: {"verdict": r["verdict"], "broken_rules": r["broken_rules"], "evidence": r["evidence"], "confidence": 1} for r in rows}
    good = e.score(rows, named, best)
    assert good["suites"]["all originals"]["macro F1"] == 1 and good["suites"]["all originals"]["evidence F1"] == 1 and good["suites"]["all originals"]["calibration error"] == 0
    assert good["consistency"]["same chat, other rules"] == {"groups": 1, "all right": 1} and good["consistency"]["answer kept in changed copies"]["kept"] == 1
    lazy = e.score(rows, named, {r["id"]: {"verdict": "allow", "confidence": .9} for r in rows})
    whole = lazy["suites"]["all originals"]
    assert whole["flags missed as allow"] == 1 and whole["allowed chats flagged"] == 0 and whole["evidence F1"] is None and whole["calibration error"] > .5
    assert lazy["consistency"]["same chat, other rules"]["all right"] == 0


def test_a_missing_or_broken_answer_is_wrong():
    rows = dev_rows()
    found = e.score(rows, e.suites(rows), {"b": {"verdict": "maybe"}})["suites"]["all originals"]
    assert found["accuracy (micro F1)"] == 0 and found["no usable answer"] == found["rows"]


def test_training_rows_cannot_be_scored():
    try:
        e.score(dev_rows(), {"x": ["t"]}, {})
    except AssertionError:
        return
    raise SystemError("a training row was scored")


def test_risk_falls_when_the_unsure_rows_are_left_out():
    found = e.risk_coverage([(.9, True), (.8, True), (.2, False), (.1, False)])
    assert found["error at 100% answered"] == .5 and found["error at 50% answered"] == 0
