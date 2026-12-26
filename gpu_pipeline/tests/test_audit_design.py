"""audit_design.py reads runs with and without reply links, measures distance, and warns about shortcuts."""

import json

import audit_design

VARIANTS = ("anchor", "decisive_change", "invariance_control", "evidence_removal")
SITUATIONS = ["M002", "M006", "M010", "M011", "M012", "M015", "M016", "M017"]


def turn(index, speaker, text, reply=None):
    return {"id": f"t{index}", "speaker": speaker, "text": text, **({"reply_to": reply} if reply else {})}


def case(family, variant, turns, flag, rules=("P1",)):
    policy = {"rules": {"A1": {"key": "minors", "stance": "always_on", "text": "x"},
                        "P1": {"key": "flirting", "stance": "forbid", "text": "No flirting."},
                        "P2": {"key": "unrelated_spam", "stance": "forbid", "text": "No spam."}},
              "rendered": "A1. x P1. No flirting. P2. No spam."}
    return {"id": f"{family}-{variant}", "conversation": {"turns": turns, "policy": policy, "target_turn": turns[-1]["id"]},
            "expected": {"violation": flag}}


def family(index, *, leak=False, reply=False, gap=0):
    """Anchor flags. The decisive lines sit gap messages before the last one. leak puts a flag word in the history."""
    background = [turn(i, "Ann" if i % 2 else "Bo", f"msg {index} {i}") for i in range(1, 3)]
    middle = [turn(10 + i, "Cy", f"thing {i}") for i in range(gap)]

    def chat(lines, flag):
        history = [*background, *(turn(5 + i, s, t + (" zebra" if leak and flag else "")) for i, (s, t) in enumerate(lines)), *middle]
        history = [{**t, "id": f"t{i}"} for i, t in enumerate(history, 1)]
        last = turn(len(history) + 1, "Ann", "last one", reply=history[len(background)]["id"] if reply and flag else None)
        return [*history, last]

    return {"family_id": f"f{index}", "mechanism_id": SITUATIONS[index % len(SITUATIONS)], "story_kind": "plain",
            "cases": [case(f"f{index}", "anchor", chat([("Ann", "bad line"), ("Bo", "bad reply")], True), True),
                      case(f"f{index}", "decisive_change", chat([("Ann", "good line"), ("Bo", "good reply")], False), False),
                      case(f"f{index}", "invariance_control", chat([("Ann", "good line"), ("Bo", "good reply")], False), False),
                      case(f"f{index}", "evidence_removal", chat([("Ann", "good line"), ("Bo", "good reply")], False), False)]}


def run(tmp_path, families):
    (tmp_path / "families.jsonl").write_text("\n".join(map(json.dumps, [*families, {"family_id": "x", "failure": "CheckError",
                                             "mechanism_id": "M002"}])))
    return str(tmp_path)


def test_distance_counts_messages_between_the_deciding_lines_and_the_last_message():
    for gap in (0, 3):
        cases = {c["id"].rsplit("-", 1)[-1]: c for c in family(1, gap=gap)["cases"]}
        assert audit_design.distance(cases) == gap


def test_audit_runs_without_reply_to_and_reports_the_design(tmp_path, capsys):
    audit_design.main([run(tmp_path, [family(i, gap=i % 2) for i in range(16)])])
    out = capsys.readouterr().out
    assert "accepted families: 16" in out
    assert "'explicit_talk': '2/3'" in out  # two accepted families and the failed one
    assert "speakers per chat: {2: 8, 3: 8}" in out
    assert "behaviour rules per chat (not always-on, not unrelated): {1: 16}" in out
    assert "8 of 16 chats have background messages" in out and "0 of 8 adjacent chats" in out
    assert "reply link on last message: not enough data" in out
    for name in ("full chat", "last 3 messages", "last message only", "history only", "rules only"):
        assert f"{name}: " in out
    assert "mood of the background: {'not recorded': 16}" in out


def test_audit_warns_about_a_label_leak_and_a_reply_link_that_gives_the_label_away(tmp_path, capsys):
    audit_design.main([run(tmp_path, [family(i, leak=True, reply=True) for i in range(24)])])
    out = capsys.readouterr().out
    assert "history only" in out.split("warnings:")[1] and "reply link on last message" in out.split("warnings:")[1]
    assert "WARNING above 0.65" in out


def test_audit_uses_keyed_background_design(tmp_path, capsys):
    story = family(1, gap=1)
    story["background"] = {"mood": "lively", "before": 2, "distance": 1}
    audit_design.main([run(tmp_path, [story])])
    out = capsys.readouterr().out
    assert "mood of the background: {'lively': 1}" in out
    assert "1 of 1 chats have background messages" in out
    assert "0 of 3 background messages" in out
