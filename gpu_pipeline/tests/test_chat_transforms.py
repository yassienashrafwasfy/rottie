import json
from collections import Counter
from copy import deepcopy
from random import Random

import pyarrow as pa
from pyarrow import parquet
from offline import schema_properties

from check_set import build, score
from fake_g4_server import answer
from g4_servers import vllm_complete
from generate_pilot import check_language, run_family
from inference import TeacherReply
from long_context import add_filler, prompt_tokens
from real_sources import write_jsonl
from server_policy import imported_policy, server_policy
from shortcut_check import balance_report
from source_rules import SOURCES
from surface import METHODS, apply_surface
from wrap_imported import select_wraps, wrap_comment


def _run_family_v2(*args, **kwargs):
    return run_family(*args, assessment_version=2, **kwargs)


def test_disguises_keep_recognizable_spelling_and_survive_parquet(tmp_path):
    expected = [
        "s3xy", "s e x y", "s-e-x-y", "sxy", "sexyyy", "sxey", "sExY", "se*y",
        "s\u200be\u200bx\u200by", "ѕexy", "yxes", "se\nxy", "||sexy||", "ｓｅｘｙ", "🇸 🇪 🇽 🇾", "śexy",
    ]
    values = [method("sexy", Random(0)) for method in METHODS.values()]
    assert values == expected
    write_jsonl(tmp_path / "surface.jsonl", [{"text": value} for value in values])
    rows = [json.loads(line) for line in (tmp_path / "surface.jsonl").read_text().splitlines()]
    parquet.write_table(pa.Table.from_pylist(rows), tmp_path / "surface.parquet")
    assert parquet.read_table(tmp_path / "surface.parquet").to_pylist() == rows
    check_language("sí, ça va très bien")


def test_shared_surface_preserves_target_and_decisive_difference():
    for i in range(200):
        anchor = {"target_turn": "t3", "turns": [
            {"id": "t1", "speaker": "Diego", "text": "Lee has the pizza"},
            {"id": "t2", "speaker": "Lee", "text": "the room is open"},
            {"id": "t3", "speaker": "Diego", "text": "I'll message Lee now"},
        ]}
        changed = deepcopy(anchor)
        changed["turns"][1]["text"] = "the room is shut"
        apply_surface([anchor, changed], str(i))
        assert anchor["turns"][-1] == changed["turns"][-1]
        assert sum(a != b for a, b in zip(anchor["turns"], changed["turns"], strict=True)) == 1


def test_long_story_labels_final_chat_and_compacts_review():
    prompts = []
    label_calls = []

    def client(messages, **options):
        prompts.append((messages, options))
        return json.dumps(answer({"messages": messages, "model": "qwen4", **options}))

    def label(messages, **options):
        prompts.append((messages, options))
        chat = json.loads(messages[1]["content"])
        notes = "Read the start of the chat. " + "Review intermediate evidence. " * 1500 + "Check the target."

        def send(payload):
            if "response_format" not in payload:
                assert payload["chat_template_kwargs"] == {"reasoning_effort": "low"}
                return TeacherReply(f" to=self<|message|>{notes}<|eom|>", "stop", 16370, 16000)
            assert payload["messages"][1] == messages[1]
            assert payload["messages"][-1]["content"].endswith("Check the target.")
            assert payload["max_tokens"] == options["max_tokens"]
            wire = payload["response_format"]["json_schema"]["schema"]
            assert "uniqueItems" not in wire["properties"]["evidence_turns"]
            result = answer({"messages": messages, "model": "muse", **options})
            result["evidence_turns"] = [chat["target_turn"]] * 2
            label_calls.append(chat["target_turn"])
            return TeacherReply(json.dumps(result), "stop", 200, 25000)

        return vllm_complete("muse", {"messages": messages, **options}, send)

    record = _run_family_v2({"family_id": "offline-long-family", "topic": "S03", "anchor_turns": 15,
                         "length": "long", "language": "french_mix", "long_context": "3500-5000",
                         "pair_variant": "anchor", "variants": ["anchor", "decisive_change",
                             "invariance_control", "evidence_removal"]},
                        client, label, client, models=("qwen4", "muse", "inkling"))
    chats = [case["conversation"] for case in record["cases"]]
    fillers = [[(t["speaker"], t["text"], t.get("time")) for t in chat["turns"] if t.get("filler")]
               for chat in chats]
    assert all(filler == fillers[0] and len(filler) > 30 for filler in fillers)
    assert all(len(chat["turns"]) > 30 and not any(t.get("filler") for t in chat["turns"][-3:]) for chat in chats)
    assert len({chat["turns"][-1]["text"] for chat in chats}) == 1
    assert all(prompt_tokens(messages) + options["max_tokens"] <= 16384 for messages, options in prompts)
    label_prompts = [json.loads(messages[1]["content"]) for messages, options in prompts
                     if "verdict" in schema_properties(options["response_format"]["schema"])]
    assert len(label_prompts) == 5 and all("lines" in prompt for prompt in label_prompts)
    assert len(label_calls) == 5
    assert all(case["expected"]["evidence_turns"] == [case["conversation"]["target_turn"]] for case in record["cases"])
    assert "shared_filler" in json.loads(prompts[-1][0][1]["content"])


def test_filler_follows_an_early_decisive_insertion():
    turns = [{"id": f"t{i}", "speaker": "A", "text": f"original {i}", "_origin": i}
             for i in range(1, 9)]
    anchor = {"turns": turns, "target_turn": "t8"}
    decisive = deepcopy(anchor)
    decisive["turns"].insert(3, {"id": "insert", "speaker": "A", "text": "decisive", "_origin": 3.75})
    chats = dict(anchor=anchor, decisive_change=decisive)
    def fill(prompt, count, offset):
        if offset == 0:
            assert "A: decisive" in prompt
        return [{"speaker": "A", "text": "let's meet for coffee by the station"} for _ in range(count)]
    add_filler(chats, [{"turn": "t4", "op": "insert_before"}], "1000-2000", ["A"],
               {"A": "casual"}, "english", "location-test", fill)
    first = next(i for i, turn in enumerate(decisive["turns"]) if turn.get("filler"))
    assert decisive["turns"][first - 1]["text"] == "decisive"
    assert anchor["turns"][first - 1].get("filler") is True


def test_wrap_exact_text_selection_and_fallback():
    def comment(i):
        return {"id": str(i), "source": "civil_comments", "source_label": i % 2,
                "strict_minor_check": i == 8, "real": True,
                "conversation": {"target_turn": "t1", "turns": [
                    {"id": "t1", "speaker": "A", "text": "bring [email], thx!"}]}}

    cases = [comment(i) for i in range(9)]
    selected = select_wraps(cases)
    assert Counter(case["source_label"] for case in cases if case["id"] in selected) == {0: 2, 1: 2}

    def writer(prompt, schema):
        return json.dumps(answer({"messages": prompt, "response_format": {"schema": schema}}))
    for target_real in (True, False):
        wrapped, preserved = wrap_comment(cases[0], writer, target_real=target_real)
        assert wrapped["conversation"]["context"] == "generated"
        assert wrapped["real"] is False
        turns = wrapped["conversation"]["turns"]
        real = next(turn for turn in turns if turn["id"] == preserved)
        assert real["text"] == cases[0]["conversation"]["turns"][0]["text"]
        assert (turns[-1]["speaker"] == real["speaker"]) == target_real
    assert wrap_comment(cases[0], lambda *_: "{}") == (cases[0], None)


def test_keyword_policy_and_check_set(tmp_path):
    for i in range(120):
        policy = imported_policy(str(i), "test", [{"text": "shit, the election and church news"}])
        assert policy == imported_policy(str(i), "test", [{"text": "shit, the election and church news"}])
    for rule in ("adult_promotion", "roleplay", "ai_images"):
        stances = {next(item["stance"] for item in server_policy(i, required_rule=rule)["rules"].values()
                        if item["key"] == rule) for i in range(100)}
        assert stances == {"forbid", "allow"}

    cases = []
    for source in ("synthetic", *SOURCES):
        for index in range(6):
            item = f"{source}-{index}"
            cases.append({"id": item, "source": source, "split": "test" if index < 5 else "train",
                          "expected": {"violation": False, "needs_human_review": False, "violated_policies": []},
                          "conversation": {"policy": server_policy(item), "target_turn": "t1",
                                           "turns": [{"id": "t1", "speaker": "A", "text": item}]}})
    # Half of the checked set is synthetic. The real sources split the rest.
    build(cases, tmp_path, count=10)
    key = [json.loads(line) for line in (tmp_path / "key.jsonl").read_text().splitlines()]
    assert Counter(row["source"] for row in key) == {"synthetic": 5, "civil_comments": 2, "reddit_gab_sexism": 1,
                                                      "wikipedia_talk": 1, "wildchat": 1}
    key = [json.loads(line) for line in (tmp_path / "key.jsonl").read_text().splitlines()]
    blind = [json.loads(line) for line in (tmp_path / "blind.jsonl").read_text().splitlines()]
    assert all(set(row) == {"id", "chat", "rules"} for row in blind)
    assert len((tmp_path / "train.jsonl").read_text().splitlines()) == 5
    answers = [{**row, "checked_by": "checker"} for row in key]
    answers[0]["verdict"] = "flag"
    assert score(key, answers)["overall"]["agreement"] == .9
    assert len(score(key, answers)["disagreements"]) == 1


def test_shortcut_gate_detects_source_and_surface_leak():
    rows = [{"source": f"source-{i // 100}", "group": str(i), "verdict": "flag" if i < 100 else "allow",
             "label": i < 100, "language": "english", "surface": ["leet"] if i < 100 else []}
            for i in range(200)]
    report = list(balance_report(rows))
    assert all(failed for _, failed in report)
    assert any("Source-only" in line for line, _ in report)
    assert any("surface leet" in line for line, _ in report)


def test_l4_real_sample_uses_all_sources_and_replays(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from l4 import batch_pilot
    from benchmark import TeacherReply

    def fake_import(sources, checkpoint, output, *, seed, per_source):
        assert sources.keys() == SOURCES.keys()
        output.mkdir()
        cases = []
        for source in sources:
            for i in range(per_source):
                item = f"{source}-{i}"
                cases.append({"id": item, "source": source, "source_id": item, "source_label": str(i % 2),
                              "split": "train", "real": True, "strict_minor_check": i == 3,
                              "conversation": {"target_turn": "t1", "policy": server_policy(item), "turns": [
                                  {"id": "t1", "speaker": "A", "text": f"Let's order veggie pizza {i}."}]}})
        write_jsonl(output / "train.jsonl", cases)
        write_jsonl(output / "test.jsonl", [])

    monkeypatch.setattr(batch_pilot, "import_sources", fake_import)
    requests = []

    @contextmanager
    def start(model, slots):
        def send(active, payload):
            assert active == model
            properties = schema_properties(payload["response_format"]["schema"])
            requests.append(next(name for field, name in (("turns", "wrap"), ("verdict", "annotate"),
                                                          ("disposition", "review")) if field in properties))
            return TeacherReply(json.dumps(answer({**payload, "model": model})), "stop")
        yield send

    teachers = {name: {"revision": "offline"} for name in batch_pilot.SLOTS}
    batch_pilot.run_real_sample(tmp_path, 4, 150, teachers, start)
    rows = list(batch_pilot.load_jsonl(tmp_path / "real_reviewed.jsonl"))
    assert Counter(row["source"] for row in rows) == dict.fromkeys(SOURCES, 4)
    assert sum(row["conversation"].get("context") == "generated" for row in rows) == 2
    assert all(row["real"] for row in rows if row["strict_minor_check"])
    assert requests.count("wrap") == 2 and requests.count("review") == 16
    previous = list(requests)
    batch_pilot.run_real_sample(tmp_path, 4, 150, teachers, start)
    assert requests == previous
