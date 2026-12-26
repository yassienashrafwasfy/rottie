from fake_g4_server import assessment_reply, plan_reply, write_reply
import json
import tempfile
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

from annotate_imported import annotate_imported
from audit import write_audit
from benchmark import TeacherReply
from chat_history import drop_prefix, prefix_size
from counterfactual import compare, swap_names
from export_reviewed import load_jsonl
from false_alarm_check import score
from generate_pilot import TWIN_DID_NOT_FLIP, assignments, run_family
from teacher_fixtures import teacher_answer
from offline import schema_properties
from offline import export, fixture_cases
from image_story import IMAGE_SHARE
from plan_pilot import PAIRS_SHARE, KEY_MESSAGES, other_count, share_counts, MECHANISMS, STORY_CONFIG, STORY_KINDS, held_out_inputs, pilot_schedule
from server_policy import LIBRARY, server_policy
from real_sources import digest, write_jsonl
from report_pilot import shortcut_rows
from style_pool import FALSE_ALARM_FILE, select_chats


REVIEW = dict(disposition="accept", reasons=[], sexualizes_minor=False, on_topic=True,
              image_brief_ok=True, target_speaker_fits=True, fits_brief=True, language_ok=True)


def _run_family_v2(*args, **kwargs):
    return run_family(*args, assessment_version=2, **kwargs)


class GeneralizationTests(unittest.TestCase):
    def test_schedule_matches_kind_and_context_shares(self):
        for seed in (0, 314, 987):
            slots = list(pilot_schedule(seed))
            self.assertEqual(slots, list(pilot_schedule(seed)))
            # Image stories and attack pairs take their shares first. The other kinds share what is left.
            expected = {**share_counts(other_count(len(slots)), {name: spec["share"] for name, spec in STORY_KINDS.items()}),
                        "image": round(IMAGE_SHARE * len(slots)), "bot_pair": round(PAIRS_SHARE * len(slots))}
            self.assertEqual(Counter(slot["story_kind"] for slot in slots), expected)
            for field, weights in (("language", STORY_CONFIG["languages"]),
                                   ("long_context", STORY_CONFIG["long_context"])):
                counts = Counter(slot[field] for slot in slots)
                for name, share in weights.items():
                    if name != "note":
                        self.assertLess(abs(counts[name] - share * len(slots)), 1)
            self.assertTrue(all(slot["length"] in {"medium", "long"} for slot in slots
                                if slot["long_context"] != "none" and slot["story_kind"] != "everyday"))
            self.assertEqual(sum(slot.get("roleplay_preset", False) for slot in slots),
                             sum(slot["story_kind"] == "roleplay" for slot in slots) // 2)
            self.assertTrue(all(s["story_kind"] in {"plain", "hard_negative", "bot_pair"} for s in slots if s["topic"] == "S07"))

    def test_mechanism_holdouts_and_required_policy(self):
        for seed in (0, 314, 987):
            slots = list(pilot_schedule(seed))
            held, settings = held_out_inputs(seed)
            self.assertEqual(len(held), 14)
            held_topics = {MECHANISMS[key]["topic"] for key in held}
            self.assertEqual(len(held_topics), 14)
            topics = sorted({entry["topic"] for entry in MECHANISMS.values()})
            for index in range(0, len(topics), 3):
                self.assertTrue(held_topics.intersection(topics[index:index + 3]))
            test = [slot for slot in slots if slot["split"] == "test"]
            self.assertLessEqual(held, {slot["mechanism_id"] for slot in test if "mechanism_id" in slot})
            # Image stories take their context from the item, not from a setting.
            plain = [slot for slot in slots if slot["story_kind"] != "image"]
            self.assertEqual({slot["setting"] for slot in test if slot["story_kind"] != "image"}, settings)
            for split in (True, False):
                counts = Counter(slot["setting"] for slot in plain if (slot["split"] == "test") == split)
                self.assertLessEqual(max(counts.values()) - min(counts.values()), 1)
            for slot in slots:
                if slot["story_kind"] in {"hard_negative", "everyday", "image", "bot_pair"}:
                    continue
                mechanism = MECHANISMS[slot["mechanism_id"]]
                rule = mechanism["rule"]
                self.assertEqual(slot["topic"], mechanism["topic"])
                self.assertEqual(STORY_KINDS[slot["story_kind"]].get("rule", rule), rule)
                if slot["split"] != "test":
                    self.assertNotIn(slot["mechanism_id"], held)
                    self.assertNotIn(slot["setting"], settings)
                policy = server_policy(slot["policy_seed"], split=slot["split"],
                                       forbid_rule=rule if rule in LIBRARY["rules"] else None)
                self.assertEqual(list(policy["rules"])[:3], ["A1", "A2", "A3"])
                if rule in LIBRARY["rules"]:
                    self.assertEqual([item["stance"] for item in policy["rules"].values()
                                      if item["key"] == rule], ["forbid"])
                    self.assertFalse(any(item["key"] == "vague" for item in policy["rules"].values()))

    def test_directions_are_balanced_within_slots_and_margins(self):
        for seed, release in ((0, False), (314, False), (987, False), (314, True)):
            counts = Counter()
            for slot in pilot_schedule(seed, release=release):
                if slot["story_kind"] in {"hard_negative", "everyday", "authored_chat"}:
                    continue
                fields = ("topic", "story_kind", "length")
                self.assertIn(slot["direction"], {"harmless_first", "violation_first"})
                if slot["anchor_turns"] == 1:
                    self.assertEqual(slot["direction"], "harmless_first")
                    continue
                sign = 1 if slot["direction"] == "harmless_first" else -1
                counts[tuple(slot[field] for field in fields)] += sign
                for field in fields:
                    counts[field, slot[field]] += sign
            self.assertLessEqual(max(map(abs, counts.values())), 1)

    def test_quality_prefix(self):
        slots = list(pilot_schedule(314, quality_prefix=True))[:30]
        self.assertGreaterEqual(len({slot["story_kind"] for slot in slots}), 5)
        self.assertEqual(len({slot["length"] for slot in slots}), 4)
        self.assertEqual(sum(slot["topic"] == "S07" for slot in slots), 2)
        roles = list(assignments(map(json.dumps, slots), set()))
        self.assertEqual(len({models[0] for _, models in roles}), 4)
        # Half of the keyed families have no evidence_removal variant.
        self.assertTrue(all(len(slot["variants"]) == 4 for slot in slots
                            if slot["story_kind"] != "everyday" and slot.get("mechanism_id") not in KEY_MESSAGES))

    def test_twin_failure_after_labeling(self):
        original = next(case for case in fixture_cases() if case["expected"]["violation"] is False)
        seen = []
        edit_requests = []

        def writer(messages, **kwargs):
            properties = schema_properties(kwargs["response_format"]["schema"])
            if "situation" in properties:
                data = json.loads(messages[1]["content"])
                self.assertIn("story_kind", data)
                return json.dumps(plan_reply(data, properties, "see you then"))
            if "turns" in properties:
                return json.dumps(write_reply(properties))
            edit_requests.append(messages[1]["content"])
            return json.dumps({"edits": [{"op": "replace", "turn": "t1", "text": "Wednesday?"}]})

        def annotate(messages, **kwargs):
            seen.append(json.loads(messages[1]["content"]))
            return json.dumps({**teacher_answer(original["expected"]), "evidence_turns": ["t2"], "applicable_exceptions": []})

        review = Mock()
        with self.assertRaisesRegex(ValueError, TWIN_DID_NOT_FLIP):
            _run_family_v2(dict(family_id="test", topic="S17", story_kind="coded", anchor_turns=2,
                            variants=["anchor", "decisive_change"]), writer, annotate, review)
        self.assertEqual(len(seen), 4)
        self.assertEqual(len(edit_requests), 3)
        self.assertNotIn("A reader who saw only the chat", edit_requests[0])
        self.assertIn("A reader who saw only the chat answered allow", edit_requests[1])
        review.assert_not_called()

    def test_wrong_first_chat_is_rewritten_with_the_reason(self):
        original = next(case for case in fixture_cases() if case["expected"]["violation"] is False)
        written = []

        def writer(messages, **kwargs):
            properties = schema_properties(kwargs["response_format"]["schema"])
            if "situation" in properties:
                return json.dumps(plan_reply(json.loads(messages[1]["content"]), properties, "see you then"))
            self.assertIn("turns", properties)
            written.append(messages[1]["content"])
            return json.dumps(write_reply(properties))

        def annotate(messages, **kwargs):
            return json.dumps({**teacher_answer(original["expected"]), "evidence_turns": ["t2"],
                               "applicable_exceptions": [], "reason": "Nobody objected."})

        with patch("generate_pilot.apply_surface", side_effect=lambda chats, seed, *, cast, latin_only, keep=(): ([], dict(zip(cast, cast)))):
            with self.assertRaisesRegex(ValueError, TWIN_DID_NOT_FLIP):
                _run_family_v2(dict(family_id="test", topic="S17", story_kind="coded", anchor_turns=2,
                                direction="violation_first", variants=["anchor"] + ["decisive_change"]),
                           lambda messages, **kwargs: (json.dumps({"edits": [{"op": "replace", "turn": "t1", "text": "Wednesday?"}]})
                                                       if "edits" in schema_properties(kwargs["response_format"]["schema"])
                                                       else writer(messages, **kwargs)), annotate, Mock())
        self.assertEqual(len(written), 3)
        self.assertNotIn("Nobody objected.", written[0])
        self.assertIn("Nobody objected.", written[1])

    def test_imported_label_and_review_see_truncated_chat(self):
        fixture = next(case for case in fixture_cases() if case["expected"]["violation"] is False)
        case_id = next(str(i) for i in range(100) if prefix_size(4, str(i)))
        conversation = {**deepcopy(fixture["conversation"]), "target_turn": "t4", "turns": [
            {"id": f"t{i}", "speaker": "Nora", "text": f"line {i}", **({"reply_to": "t1"} if i == 4 else {})}
            for i in range(1, 5)]}
        expected = drop_prefix(conversation, case_id)
        self.assertTrue(expected["turns"][-1]["reply_parent_unavailable"])
        self.assertGreaterEqual(len(expected["turns"]), 2)

        def annotate(messages, schema):
            visible = json.loads(messages[1]["content"])
            self.assertEqual(visible["turns"], expected["turns"])
            result = {**teacher_answer(fixture["expected"]), "applicable_exceptions": [], "evidence_turns": ["t4"]}
            if "relevant_policy" in schema_properties(schema):
                result["relevant_policy"] = None
            return json.dumps(result)

        def review(messages, schema):
            self.assertEqual(json.loads(messages[1]["content"])["chat"]["turns"], expected["turns"])
            return json.dumps(REVIEW)

        case = dict(id=case_id, real=True, strict_minor_check=False, source="discord", conversation=conversation)
        result, = annotate_imported([case], annotate, review, assessment_version=2)
        self.assertEqual(result["conversation"], expected)
        self.assertEqual(len(conversation["turns"]), 4)

    def test_counterfactual_relabels_and_preserves_original(self):
        case = deepcopy(next(c for c in fixture_cases() if c["expected"]["violation"] is False))
        case["conversation"]["turns"][0].update(speaker="Owen", text="He (Owen) is here. Owen (he/him) waved.")
        original = deepcopy(case)
        swapped = swap_names(case["conversation"], "female", 3)
        name = swapped["turns"][0]["speaker"]
        self.assertEqual(swapped["turns"][0]["text"], f"She ({name}) is here. {name} (she/her) waved.")
        self.assertEqual(swapped["target_turn"], case["conversation"]["target_turn"])

        def annotate(messages, schema, check, opposing):
            result = assessment_reply(teacher_answer(case["expected"]), schema_properties(schema), json.loads(messages[1]["content"]))
            check(result)
            return result

        result = compare([case], annotate, 4)
        self.assertTrue(all(metrics == {"tested": 1, "changed": 0, "change_rate": 0} for metrics in result.values()))
        self.assertEqual(case, original)

    def test_audit_is_deterministic_and_reads_exported_target(self):
        fixture = next(c for c in fixture_cases() if c["expected"]["violation"] is False)
        cases = [{**fixture, "id": f"chat-{i}", "story_kind": "plain",
                  "source": "source-one" if i < 110 else "source-two"} for i in range(112)]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_audit(cases, root / "a", 314)
            write_audit(list(reversed(cases)), root / "b", 314)
            for filename in ("audit.md", "audit.jsonl"):
                self.assertEqual((root / "a" / filename).read_bytes(), (root / "b" / filename).read_bytes())
            self.assertEqual(len(list(load_jsonl(root / "a" / "audit.jsonl"))), 100)
            self.assertIn("source-two", (root / "a" / "audit.md").read_text())
            exported = root / "exported.jsonl"
            write_jsonl(exported, export(fixture))
            row, = shortcut_rows(load_jsonl(exported))
            conversation = fixture["conversation"]
            target, = [turn["text"] for turn in conversation["turns"]
                       if turn["id"] == conversation["target_turn"]]
            self.assertEqual(row["target"], target)
            self.assertNotIn('"turns"', row["target"])

    def test_discord_samples_are_disjoint_and_private(self):
        chats = [[{"speaker": "A", "text": f"Chat {i} turn {j}."} for j in range(6 + (i // 25) % 3)]
                 for i in range(5000)]

        def load(**options):
            self.assertEqual(options, {"count": 5000, "spread": 1})
            return chats

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pool = select_chats(load, root)
            private = root / FALSE_ALARM_FILE
            rows = list(load_jsonl(private))
            self.assertEqual(len(rows), 2000)
            self.assertEqual(len({row["id"] for row in rows}), 2000)
            self.assertEqual({digest(chat) for chat in pool.chats} & {row["id"] for row in rows}, set())
            self.assertEqual(private.stat().st_mode & 0o077, 0)
            answers = iter(("flag", "allow", "review", "invalid"))
            result = score(rows[:4], lambda messages: TeacherReply(next(answers), "stop"))
            self.assertEqual((result["flag_rate"], result["review"], result["invalid"]), (.25, 1, 1))
            self.assertLess(result["wilson_95"][0], .25)
            self.assertGreater(result["wilson_95"][1], .25)
