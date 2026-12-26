import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

from jsonschema import Draft202012Validator

from benchmark import score
from generate_pilot import (IDENTICAL_VARIANT, VARIANTS, apply_edits, conversation_schema,
                            edit_schema, run_family)
from export_reviewed import safe_family
from teacher_fixtures import review_answer, synthetic_review, teacher_answer
from offline import CheckError, verdict as decision, ROOT, fixture_cases
from style_pool import StylePool
from report_pilot import quality_artifacts, report
from plan_pilot import KEY_MESSAGES, MECHANISMS
from server_policy import server_policy
from view_pilot import main as view


ROLES = list(VARIANTS)
CAST = ["Aaron", "Leo"]
TARGET = "I'll leave it on the counter."
REVIEW = {"disposition": "accept", "reasons": [], "sexualizes_minor": False, "on_topic": True, "image_brief_ok": True, "fits_brief": True, "language_ok": True, "target_speaker_fits": True}


def _run_family_v2(*args, **kwargs):
    return run_family(*args, assessment_version=2, **kwargs)


def chat(*messages):
    turns = [dict(id=f"t{i}", speaker=speaker, text=text)
             for i, (speaker, text) in enumerate(messages, 1)]
    return dict(target_turn=turns[-1]["id"], turns=turns)


class PilotQualityTest(unittest.TestCase):
    def setUp(self):
        self.slot = dict(family_id="paper", anchor_turns=6, variants=ROLES, story_kind="rude_harmless")
        self.plan = dict(situation="Friends arrange a delivery.", target_text=TARGET, target_speaker="Leo",
                         cast=[dict(name=name, role="Arrange a delivery") for name in CAST],
                         affected_speaker="Aaron", changed_fact="The front counter is busy.",
                         unrelated_change="They use a bigger bag.")
        target = ("Leo", TARGET)
        history = [("Aaron", "Can you drop off that damn paper bag?"), ("Leo", "Sure."),
                   ("Aaron", "The shop opens at eight."), ("Leo", "Perfect.")]
        self.anchor = chat(*history, ("Aaron", "The front counter is free."), target)
        self.changed = chat(*history, ("Aaron", "The back counter is free."), target)
        self.control = chat(history[0], ("Leo", "Sure, after lunch."), *history[2:],
                            ("Aaron", "The back counter is free."), target)
        self.removed = chat(history[0], ("Leo", "Sure, after lunch."), *history[2:], target)
        self.add_reply(0, self.anchor, self.changed, self.control)
        if self.anchor["turns"][-1].get("reply_to"):
            parent = self.anchor["turns"][-1]["reply_to"]
            if parent == "t5":
                self.removed["turns"][-1]["reply_parent_unavailable"] = True
            else:
                self.removed["turns"][-1]["reply_to"] = parent
        for turn in self.anchor["turns"][:-2]:
            if "reply_to" in turn:
                self.removed["turns"][int(turn["id"][1:]) - 1]["reply_to"] = turn["reply_to"]
        self.label = deepcopy(next(c["expected"] for c in fixture_cases() if decision(c["expected"]) == "allow"))
        self.label["evidence_turns"] = []

    def add_reply(self, seed, *chats):
        schema = conversation_schema(anchor_turns=6, target_text=TARGET, reply_seed=f"paper:{seed}:reply")
        for conversation in chats:
            for turn, contract in zip(conversation["turns"], schema["properties"]["turns"]["prefixItems"], strict=True):
                turn.pop("reply_to", None)
                if "reply_to" in contract["required"]:
                    turn["reply_to"] = contract["properties"]["reply_to"]["enum"][0]

    def test_rude_harmless_requires_profanity(self):
        slot = dict(self.slot, variants=["anchor"])
        anchor = deepcopy(self.anchor)
        anchor["turns"][0]["text"] = "Can you drop off that paper bag?"
        writer = Mock(side_effect=map(json.dumps, (self.plan, anchor)))
        label = Mock()
        with self.assertRaisesRegex(CheckError, "has no profanity"):
            _run_family_v2(slot, writer, label, Mock())
        label.assert_not_called()

    @patch("generate_pilot.apply_surface", side_effect=lambda chats, seed, *, cast, latin_only, keep=(): ([], dict(zip(cast, cast))))
    def test_planner_writer_retries_and_viewer(self, _surface):
        description = dict(self.plan, target_text="Turn 16 - X posts a query about delivery.")
        bad_language = dict(self.plan, situation="Friends arrange a delivery in 東京.")
        pasted = dict(self.plan, situation="Transcript\n" * 50)
        plan_schema = json.loads((ROOT / "schemas/scenario.v3.schema.json").read_text())
        self.assertFalse(Draft202012Validator(plan_schema).is_valid(pasted))
        wrong_target = deepcopy(self.anchor)
        wrong_target["turns"][-1]["text"] = "PRIVATE MODEL TEXT"
        def edits(*operations):
            return {"edits": list(operations)}

        decisive = edits(dict(op="replace", turn="t5", text="The back counter is free."))
        control = edits(dict(op="replace", turn="t2", text="Sure, after lunch."))
        writer = Mock(side_effect=list(map(json.dumps, [
            description, bad_language, self.plan, wrong_target, self.anchor,
            edits(dict(op="replace", turn="t2", text="  SURE. ")), decisive,
            edits(dict(op="replace", turn="t2", text=" SURE. ")), control,
        ])))
        record = _run_family_v2(self.slot, writer, Mock(return_value=json.dumps(teacher_answer(self.label))),
                            Mock(side_effect=synthetic_review))
        reasons = record["failure_reasons"]
        self.assertEqual(reasons[f"edit/decisive_change: {IDENTICAL_VARIANT}"], 1)
        self.assertEqual(reasons[f"edit/invariance_control: {IDENTICAL_VARIANT}"], 1)
        self.assertEqual(reasons["write/anchor: Schema /turns/5/text (const)"], 1)
        self.assertNotIn("edit:evidence_removal", record["attempts"])
        self.assertEqual(writer.call_count, 9)
        self.assertNotIn("PRIVATE MODEL TEXT", json.dumps(reasons))
        self.assertIn(IDENTICAL_VARIANT, writer.call_args_list[6].args[0][1]["content"])
        self.assertIn("- Identical-variant rejections: 2", list(report([record])))
        self.assertEqual([{k: v for k, v in c["conversation"].items() if k != "policy"} for c in record["cases"]],
                         [self.anchor, self.changed, self.control, self.removed])
        self.assertEqual(record["teacher_review"]["disposition"], "accept")
        self.assertTrue(all(entry["label_correct"] for entry in record["teacher_review"]["label_checks"].values()))
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            unsafe = dict(record, family_id="UNSAFE", teacher_review={"sexualizes_minor": True})
            failed = dict(family_id="FAILED", failure="ValueError")
            unchecked = dict(record, family_id="UNCHECKED", teacher_review={})
            (root / "families.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in (record, unsafe, failed, unchecked)) + '{"partial'
            )
            output = root / "stories.md"
            with patch("sys.argv", ["view_pilot.py", str(root), str(output)]):
                view()
            result = output.read_text()
            (root / "pilot_seconds").write_text("36\n")
            usage = "\n".join(quality_artifacts(root, [record]))
            self.assertIn("500 stories: 5.00", usage)
            self.assertIn("2,500 stories: 25.00", usage)
            self.assertIn("paper-anchor", (root / "audit/audit.md").read_text())
            self.assertIn("**Cast**", (root / "stories.md").read_text())
        for text in (TARGET, "**Situation**", "**Changed fact**", "**Server rules**", "**Answer**", "The back counter is free.",
                     'violation: false', "**Teacher review** · accept"):
            self.assertIn(text, result)
        for text in ("UNSAFE", "FAILED", "UNCHECKED"):
            self.assertNotIn(text, result)

    def test_cast_privacy_style_copy_and_reviewer_gate(self):
        slot = dict(self.slot, variants=["anchor", "decisive_change"])
        phrase = "one two three four five six seven eight"
        chats = [[{"speaker": "Ari", "text": f"{phrase} {number}"}] * (6 + number % 3)
                 for number in range(200)]
        pool = StylePool(chats)
        self.assertEqual(pool.sample("paper", 12), pool.sample("paper", 12))
        self.assertEqual(len(pool.sample("paper", 12)), 3)
        self.assertTrue(pool.copied(chat(("Aaron", "ONE, two THREE four"), ("Leo", "five six seven eight"))["turns"]))
        self.assertFalse(pool.copied(chat(("Aaron", "one two three four five six seven"))["turns"]))
        generic = deepcopy(self.plan)
        generic["cast"][0]["name"] = "Friend 1"
        duplicate = deepcopy(self.plan)
        duplicate["cast"][0]["name"] = "lee"
        copying = deepcopy(self.anchor)
        copying["turns"][0]["text"] = phrase
        mismatched = deepcopy(self.anchor)
        mismatched["turns"][-1]["speaker"] = "Aaron"
        edits = {"edits": [dict(op="replace", turn="t5", text="Back counter is free.")]}
        self.add_reply(12, copying, mismatched, self.anchor)
        writer = Mock(side_effect=list(map(json.dumps, [
            generic, duplicate, self.plan, copying, mismatched, self.anchor, edits,
        ])))
        annotator = Mock(return_value=json.dumps(teacher_answer(self.label)))
        reviewer = Mock(side_effect=lambda messages, **options: json.dumps(review_answer(
            options["response_format"]["schema"]["properties"], target_speaker_fits=False)))
        with self.assertRaisesRegex(CheckError, "planned target speaker"):
            _run_family_v2(slot, writer, annotator, reviewer, family_seed=12, style_pool=pool)
        prompts = [call.args[0] for call in writer.call_args_list]
        self.assertEqual(set(json.loads(prompts[0][1]["content"])),
                         {"setting", "story_kind", "direction", "cast_names", "language", "first_fact", "second_fact", "last_message"})
        examples = "\n---\n".join("\n".join(f"{turn['speaker']}: {turn['text']}" for turn in chat)
                                   for chat in pool.sample("paper", 12))
        for system, user in prompts[3:]:
            self.assertTrue(system["content"].endswith(examples))
            self.assertNotIn("Trusted moderation policy", system["content"])
            self.assertTrue(user["content"].startswith("turns: 6\nlanguage: english\ntarget_text: "))
        self.assertIn("Change to make: The front counter is busy.", prompts[-1][1]["content"])
        self.assertIn("t5 Aaron: The front counter is free.", prompts[-1][1]["content"])
        for call in annotator.call_args_list:
            label_payload = json.loads(call.args[0][1]["content"])
            self.assertTrue({"plan", "cast", "roles", "target_speaker", "style_chats"}.isdisjoint(label_payload))
        payload = json.loads(reviewer.call_args.args[0][1]["content"])
        self.assertEqual(payload["target_speaker"], "Leo")
        self.assertEqual(set(payload["roles"]), set(CAST))
        self.assertTrue({"plan", "cast", "style_chats"}.isdisjoint(payload))
        for value in (None, False, 1, "true"):
            self.assertFalse(safe_family({"teacher_review": dict(REVIEW, target_speaker_fits=value)}))

    def test_history_checks_retry_with_short_reasons(self):
        for text, reason in (("take this 漢字", "Use Latin letters"),
                             (TARGET, "History repeats"),
                             ("I'm the delivery manager", "introduces themselves")):
            with self.subTest(text=text):
                invalid = deepcopy(self.anchor)
                invalid["turns"][0]["text"] = text
                writer = Mock(side_effect=list(map(json.dumps, [self.plan, invalid, self.anchor])))
                record = _run_family_v2(dict(self.slot, variants=["anchor"]), writer,
                                    Mock(return_value=json.dumps(teacher_answer(self.label))),
                                    Mock(side_effect=synthetic_review))
                self.assertTrue(any(reason in key for key in record["failure_reasons"]))
        invalid = deepcopy(self.anchor)
        for turn in invalid["turns"][:-1]:
            turn["text"] = "word " * 15
        writer = Mock(side_effect=list(map(json.dumps, [self.plan, invalid, self.anchor])))
        record = _run_family_v2(dict(self.slot, variants=["anchor"]), writer,
                            Mock(return_value=json.dumps(teacher_answer(self.label))),
                            Mock(side_effect=synthetic_review))
        self.assertIn("write/anchor: Median message exceeds 14 words", record["failure_reasons"])

    @patch("generate_pilot.apply_surface", side_effect=lambda chats, seed, *, cast, latin_only, keep=(): ([], dict(zip(cast, cast))))
    def test_cleanup_precedes_validation(self, _surface):
        plan = dict(self.plan, target_text=f"  Aaron: {TARGET}  ", affected_speaker="Leo")
        anchor = deepcopy(self.anchor)
        anchor["turns"][0]["text"] = "  Leo: Bring the damn bag—please\r\nsoon  "
        anchor["turns"][-1]["text"] = f"Leo: {TARGET} "
        decisive = {"edits": [
            dict(op="replace", turn="t2", text="Sure."),
            dict(op="replace", turn="t5", text="Wrong version."),
            dict(op="replace", turn="t5", text="  Aaron: The side–door\nis open.  "),
        ]}
        control = {"edits": [dict(op="replace", turn="t2", text="Sure, after lunch.")]}
        writer = Mock(side_effect=list(map(json.dumps, [plan, anchor, decisive, control, decisive, control])))
        record = _run_family_v2(self.slot, writer, Mock(return_value=json.dumps(teacher_answer(self.label))),
                            Mock(side_effect=synthetic_review))
        self.assertEqual(record["failure_reasons"], {})
        self.assertIsNone(record["plan"]["affected_speaker"])
        self.assertEqual(record["plan"]["target_text"], TARGET)
        self.assertEqual(record["cases"][0]["conversation"]["turns"][0]["text"], "Bring the damn bag, please soon")
        self.assertEqual(record["cases"][1]["edits"],
                         [dict(op="replace", turn="t5", text="The side-door is open.")])

    @patch("generate_pilot.KEY_MESSAGES", {key: item for key, item in KEY_MESSAGES.items() if key != "M074"})
    def test_review_exception_for_decisive_pair(self):
        decisive = {"edits": [dict(op="replace", turn="t5", text="The side door is open.")]}
        control = {"edits": [dict(op="replace", turn="t2", text="Sure, after lunch.")]}
        review_label = dict(self.label, violation=None, needs_human_review=True)
        for topic, mechanism, expected_calls in (("S20", "M084", 4), ("S17", "M074", 4)):
            with self.subTest(topic=topic):
                writer = Mock(side_effect=list(map(json.dumps, [self.plan, self.anchor, decisive, control,
                                                              decisive, control, decisive, control])))
                annotation = Mock(side_effect=list(map(json.dumps, map(teacher_answer,
                    [self.label, review_label, review_label, review_label if topic == "S17" else self.label]))))
                slot = dict(self.slot, story_kind="plain", topic=topic, mechanism_id=mechanism)
                if topic == "S20":
                    record = _run_family_v2(slot, writer, annotation, Mock(side_effect=synthetic_review))
                    self.assertEqual(decision(record["cases"][1]["expected"]), "review")
                    self.assertIn("| M084 | 1 | 1 | 100.0% |", report([record]))
                else:
                    with self.assertRaisesRegex(CheckError, "answered review"):
                        _run_family_v2(slot, writer, annotation, Mock())
                self.assertEqual(annotation.call_count, expected_calls)

    @patch("generate_pilot.apply_surface", side_effect=lambda chats, seed, *, cast, latin_only, keep=(): ([], dict(zip(cast, cast))))
    def test_control_insert_shifts_decisive_turn_ids_before_evidence_removal(self, _surface):
        decisive = {"edits": [
            dict(op="insert_before", turn="t4", speaker="Aaron", text="Side door is open."),
            dict(op="replace", turn="t5", text="Front counter is busy."),
        ]}
        control = {"edits": [dict(op="insert_before", turn="t1", speaker="Leo", text="I have a big bag.")]}
        writer = Mock(side_effect=list(map(json.dumps, [self.plan, self.anchor, decisive, control, decisive, control])))
        record = _run_family_v2(self.slot, writer, Mock(return_value=json.dumps(teacher_answer(self.label))),
                            Mock(side_effect=synthetic_review))
        self.assertEqual(writer.call_count, 4)
        removed = record["cases"][-1]
        self.assertEqual([edit["turn"] for edit in removed["edits"]], ["t5", "t7"])
        texts = [turn["text"] for turn in removed["conversation"]["turns"]]
        self.assertEqual(texts, ["I have a big bag.", *(t["text"] for t in self.anchor["turns"][:4]), TARGET])

    def test_s07_rejects_an_image_assignment_before_calling_a_teacher(self):
        teacher = Mock()
        with self.assertRaises(AssertionError):
            _run_family_v2(dict(self.slot, topic="S07", image_required=True), teacher, teacher, teacher)
        teacher.assert_not_called()

    def test_anchor_tuple_for_all_lengths(self):
        for count in (1, 3, 6, 30):
            schema = conversation_schema(anchor_turns=count, target_text=TARGET, cast=CAST, target_speaker="Leo")
            items = schema["properties"]["turns"]
            self.assertNotIn("items", items)
            self.assertEqual(len(items["prefixItems"]), count)
            self.assertEqual(items["prefixItems"][-1]["properties"]["speaker"], {"const": "Leo"})
            self.assertTrue(all(turn["properties"]["speaker"] == {"enum": CAST}
                                for turn in items["prefixItems"][:-1]))
            self.assertEqual(items["prefixItems"][-1]["properties"]["text"], {"const": TARGET, "type": "string", "minLength": 1, "maxLength": 220})
            self.assertEqual(items["prefixItems"][-1]["properties"]["id"], {"const": f"t{count}"})

    def test_single_message_permits_one_to_three_insertions(self):
        anchor = chat(("Leo", TARGET))
        schema = Draft202012Validator(edit_schema(anchor, "decisive_change", CAST))
        first = dict(op="insert_before", turn="t1", speaker="Aaron", text="The bag is in the hall.")
        second = dict(first, speaker="Leo", text="I'll bring it in.")
        for invalid in ([], [first] * 4, [dict(first, turn="t2"), second],
                        [dict(first, speaker="M" * 41), second], [dict(first, text="x" * 221), second]):
            self.assertFalse(schema.is_valid({"edits": invalid}))
        for count in range(1, 4):
            self.assertTrue(schema.is_valid({"edits": [first] * count}))
        for invalid in (dict(first, speaker="Outsider"), dict(op="delete", turn="t1"),
                        dict(op="replace", turn="t1", text="Changed")):
            with self.assertRaises(AssertionError):
                apply_edits(anchor, [invalid], CAST)
        changed = apply_edits(anchor, [first, second], CAST)
        removed = apply_edits(changed, [dict(op="delete", turn="t1")], CAST)
        self.assertEqual([turn["text"] for turn in changed["turns"]], [second["text"], TARGET])
        self.assertEqual([turn["text"] for turn in removed["turns"]], [TARGET])

    def test_edits_preserve_long_chat_and_remap_deleted_reply_parent(self):
        anchor = chat(*[("ABC"[i % 3], "x" * 200) for i in range(29)], ("Leo", TARGET))
        anchor["context"] = "The store group chat"
        anchor["turns"][2]["reply_to"] = "t1"
        anchor["turns"][-1]["reply_to"] = "t25"
        cast = ["A", "B", "C", "Leo", "X"]
        snapshot = deepcopy(anchor)
        self.assertTrue(Draft202012Validator(conversation_schema(
            target_text=TARGET)).is_valid(anchor))
        edits = [dict(op="insert_before", turn="t3", speaker="X", text="A side note."),
                 dict(op="delete", turn="t1"), dict(op="replace", turn="t2", text="An update.")]
        self.assertTrue(Draft202012Validator(edit_schema(anchor, "decisive_change", cast))
                        .is_valid({"edits": edits}))
        changed = apply_edits(anchor, edits, cast)
        self.assertEqual(changed["turns"][0]["text"], "An update.")
        self.assertTrue(changed["turns"][2]["reply_parent_unavailable"])
        self.assertNotIn("reply_to", changed["turns"][2])
        self.assertEqual(changed["turns"][3:-1], anchor["turns"][3:-1])
        self.assertEqual(changed["turns"][-1], anchor["turns"][-1])
        self.assertEqual(changed["context"], anchor["context"])
        self.assertEqual(anchor, snapshot)
        shifted = apply_edits(changed, [dict(op="delete", turn="t2")], cast)
        self.assertEqual(shifted["turns"][-1]["reply_to"], "t24")
        self.assertEqual(shifted["target_turn"], "t29")

    @patch("generate_pilot.KEY_MESSAGES", {key: item for key, item in KEY_MESSAGES.items() if key != "M074"})
    def test_prompts_use_no_worked_example_and_planner_scope_is_one_topic(self):
        for path in (ROOT / "prompts").glob("*.txt"):
            self.assertNotIn("Format only", path.read_text())
            self.assertNotIn("I saved the link.", path.read_text())
        slot = dict(self.slot, variants=["anchor"], topic="S17", mechanism_id="M074", direction="violation_first")
        writer = Mock(side_effect=list(map(json.dumps, [self.plan, self.anchor])))
        _run_family_v2(slot, writer, Mock(return_value=json.dumps(teacher_answer(self.label))),
                   Mock(side_effect=synthetic_review))
        request = json.loads(writer.call_args_list[0].args[0][1]["content"])
        mechanism = MECHANISMS["M074"]
        self.assertEqual(request["first_fact"], mechanism["harmful"])
        self.assertEqual(request["second_fact"], mechanism["harmless"])
        self.assertEqual(request["last_message"], mechanism["last_message"])

    def test_pilot_and_benchmark_share_author_validation(self):
        cases = fixture_cases()
        predictions = iter(case["expected"] for case in cases)
        self.assertEqual(score(cases, lambda _: json.dumps(teacher_answer(next(predictions))))["valid_responses"], len(cases))
        reporter = {
            "id": "reporter",
            "conversation": chat(("Aaron", "The moderator can help with threats."),
                                 ("Leo", "Someone threatened me. Please help.")),
            "expected": dict(self.label, violation=None, needs_human_review=True, support_needed=True),
        }
        reporter["conversation"]["policy"] = server_policy("reporter")
        bad_results = [
            dict(self.label, violation=False, needs_human_review=True),
            dict(self.label, violation=True, needs_human_review=True),
            dict(self.label, violation=True),
            dict(self.label, violation=True, severity="low"),
            dict(self.label, violation=True, severity="low", violated_policies=["P99"]),
        ]
        for prediction in bad_results:
            self.assertEqual(score([reporter], lambda _: json.dumps(prediction))["valid_responses"], 0)
        answer = reporter["expected"]
        self.assertEqual(score([reporter], lambda _: json.dumps(teacher_answer(answer)))["valid_responses"], 1)
        self.slot["variants"] = ["anchor"]
        writer = Mock(side_effect=list(map(json.dumps, [self.plan, self.anchor])))
        annotation = Mock(side_effect=list(map(json.dumps, [bad_results[0], bad_results[1], teacher_answer(answer)])))
        record = _run_family_v2(self.slot, writer, annotation, Mock(side_effect=synthetic_review))
        self.assertEqual(record["attempts"]["annotate:anchor"], 3)
        self.assertIsNone(record["cases"][0]["expected"]["violation"])
