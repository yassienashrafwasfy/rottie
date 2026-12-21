import json
import re
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from annotate_imported import annotate_imported
from export_reviewed import load_jsonl
from mix import seal_batch
from teacher_fixtures import teacher_answer
from offline import schema_properties
from offline import ANSWER_FIELDS, CheckError, check_assessment, export, fixture_cases
from plan_pilot import pilot_schedule
from real_sources import write_jsonl
from source_rules import SOURCES
from server_policy import (HELD_OUT, LIBRARY, TEST_RULES, check_policy_split,
                           flippable_rules, opposing_policy, server_policy)


REVIEW = dict(disposition="accept", reasons=[], sexualizes_minor=False, on_topic=True, image_brief_ok=True, target_speaker_fits=True, fits_brief=True, language_ok=True)
BRIEF = "Two adults wearing winter coats beside a hiking trail."


def allowed_case():
    return next(case for case in fixture_cases() if case["id"] == "photo_request_anchor")


class ServerPolicyTests(unittest.TestCase):
    def test_two_thousand_seeds_and_flips(self):
        rule_words = set(LIBRARY["unrelated"]) | set(LIBRARY["always_on"]["rules"].values())
        rule_words.update(LIBRARY["vague"]["forbid"])
        rule_words.update(text for texts in LIBRARY["exceptions"].values() for text in texts)
        rule_words.update(text for stances in LIBRARY["rules"].values()
                          for texts in stances.values() for text in texts)
        presets = Counter()
        vague = noise = joined = 0
        for seed in range(2000):
            policy = server_policy(seed)
            self.assertEqual(policy, server_policy(seed))
            presets[policy["preset"]] += 1
            rules = policy["rules"]
            self.assertEqual(list(rules), ["A1", "A2", "A3", *(f"P{i}" for i in range(1, len(rules) - 2))])
            self.assertTrue(4 <= len(rules) - 3 <= 12)
            self.assertEqual(len(rules), len({rule["key"] for rule in rules.values()}))
            self.assertTrue(1 <= sum(rule["key"].startswith("unrelated_") for rule in rules.values()) <= 4)
            self.assertLessEqual(sum(rule["stance"] == "exception" for rule in rules.values()), 2)
            raw = policy["rendered"].splitlines()
            self.assertEqual(raw[0], LIBRARY["always_on"]["note"])
            for number, rule in rules.items():
                self.assertIn(f"{number}. ", policy["rendered"])
                self.assertIn(rule["text"], rule_words)
                if number.startswith("A"):
                    self.assertIn(f"{number}. {rule['text']}", raw)
                else:
                    noise += f"{number}. {rule['text']}" not in raw
            joined += any(len(re.findall(r"(?:^| )P\d+\. ", line)) > 1 for line in raw)
            self.assertEqual([line for line in raw if not re.match(r"[AP]\d+\. ", line)],
                             [LIBRARY["always_on"]["note"], "Server rules"])
            before = {rule["key"]: rule for rule in rules.values()}
            for stance in ("forbid", "allow"):
                for key in LIBRARY["presets"][policy["preset"]].get(stance, ()):
                    if "vague" not in before or stance == "allow" or key == "harassment":
                        self.assertEqual(before[key]["stance"], stance)
                    else:
                        self.assertNotIn(key, before)
            if "vague" in before:
                vague += 1
                self.assertEqual({r["key"] for r in rules.values()
                                  if r["stance"] == "forbid" and not r["key"].startswith("unrelated_")},
                                 {"harassment", "vague"})
            self.assertFalse({r["text"].casefold().removesuffix(".") for r in rules.values()} & HELD_OUT)
            held_out = server_policy(seed, split="test")
            self.assertEqual(held_out, server_policy(seed, split="test"))
            check_policy_split(held_out, "test")
            self.assertTrue(any(rule["text"] in TEST_RULES[rule["key"]][rule["stance"]]
                                for rule in held_out["rules"].values() if rule["key"] in TEST_RULES))
            with self.assertRaises(AssertionError):
                check_policy_split(held_out, "train")
            key = next(iter(flippable_rules(policy).values()))
            opposite = opposing_policy(policy, key, seed)
            self.assertEqual(opposite, opposing_policy(json.loads(json.dumps(policy, sort_keys=True)), key, seed))
            after = {rule["key"]: rule for rule in opposite["rules"].values()}
            self.assertEqual(before.keys(), after.keys())
            self.assertEqual([k for k in before if before[k] != after[k]], [key])
            self.assertEqual({before[key]["stance"], after[key]["stance"]}, {"allow", "forbid"})
        self.assertAlmostEqual(vague / 2000, .20, delta=.035)
        self.assertGreater(noise, 1000)
        self.assertGreater(joined, 100)
        for preset, count in presets.items():
            self.assertAlmostEqual(count / 2000, LIBRARY["presets"][preset]["share"], delta=.035)

    def test_answer_constraints_and_key_order(self):
        case = allowed_case()
        policy = next(server_policy(i) for i in range(200)
                      if {"allow", "exception"} <= {r["stance"] for r in server_policy(i)["rules"].values()})
        ids = {rule["stance"]: number for number, rule in policy["rules"].items()}
        case["conversation"]["policy"] = policy
        expected = case["expected"]

        def check(**patch):
            check_assessment({**expected, **patch}, policy, ["t1", "t2"])

        for patch in (
            {"violation": 0}, {"violation": None}, {"needs_human_review": True},
            {"violation": None, "needs_human_review": 1},
            {"severity": "low"}, {"violated_policies": [ids["forbid"]]},
            {"violation": True, "severity": "low"}, {"violation": True, "violated_policies": ["A1"]},
            {"violation": True, "severity": "low", "violated_policies": [ids["allow"]]},
            {"violation": True, "severity": "low", "violated_policies": ["P99"]},
            {"applicable_exceptions": [ids["forbid"]]}, {"applicable_exceptions": ["P99"]},
            {"applicable_exceptions": ["A1"]}, {"reasoning": "too short"},
            {"reasoning": "word " * 421}, {"reason": " "}, {"evidence_turns": ["t3"]},
        ):
            with self.subTest(patch=patch), self.assertRaises(CheckError):
                check(**patch)
        check(violation=None, needs_human_review=True)
        check(applicable_exceptions=[ids["allow"], ids["exception"]])
        for number in ("A1", ids["forbid"]):
            check(violation=True, severity="high", violated_policies=[number], evidence_turns=["t2"])
        fast, standard, thinking = export(case)
        self.assertEqual(fast["messages"][-1]["content"], "allow")
        text = standard["messages"][-1]["content"]
        self.assertEqual(tuple(json.loads(text)), ANSWER_FIELDS)
        self.assertEqual(thinking["messages"][-1]["content"], text)
        self.assertEqual(thinking["reasoning"], expected["reasoning"])
        self.assertNotIn("<think>", text)
        self.assertNotIn("preset", standard["messages"][0]["content"])
        self.assertNotIn("policy_id", standard["messages"][1]["content"])

    def test_schedule_and_imported_pairs_with_fakes(self):
        schedule = list(pilot_schedule(314))
        # Pictures now come from image stories only, and never in S07 chats.
        self.assertFalse(any("image_required" in slot for slot in schedule))
        self.assertEqual(sum(slot["story_kind"] == "image" for slot in schedule), 25)
        self.assertFalse(any(slot["topic"] == "S07" for slot in schedule if slot["story_kind"] == "image"))
        # Everyday stories have no second policy.
        self.assertEqual(sum(slot["pair_variant"] in slot["variants"] for slot in schedule),
                         sum(slot["story_kind"] not in {"everyday", "image"} for slot in schedule))
        cases = [dict(allowed_case(), id=f"import-{i}", source="alpha", split="train",
                      real=True, strict_minor_check=True) for i in range(8)]
        calls = Counter()

        def annotate(messages, schema):
            calls["annotate"] += 1
            result = teacher_answer(cases[0]["expected"])
            if "relevant_policy" in schema_properties(schema):
                result["relevant_policy"] = schema_properties(schema)["relevant_policy"]["enum"][0] if calls["annotate"] > 4 else None
            if "sexualizes_minor" in schema_properties(schema):
                result["sexualizes_minor"] = False
            return json.dumps(result)

        def review(messages, schema):
            self.assertNotIn("sexualizes_minor", messages[1]["content"])
            calls["review"] += 1
            self.assertIn(LIBRARY["severity"]["high"], messages[0]["content"])
            return json.dumps(REVIEW)

        labeled = list(annotate_imported(cases, annotate, review, assessment_version=2))
        self.assertEqual(calls, {"annotate": 10, "review": 8})
        self.assertTrue(all(case["labeler_safety_ok"] is True and "sexualizes_minor" not in case["expected"]
                            for case in labeled))
        pairs = [case for case in labeled if "opposing" in case]
        self.assertEqual(len(pairs), 2)
        self.assertTrue(all(len(list(export(pair))) == 6 for pair in pairs))
        self.assertTrue(all(case["split"] == "train" for case in labeled))

    def test_mix_quota_keeps_pairs_and_images_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            sources = {}
            # Half of the labels are synthetic and each real source has an eighth.
            for i, source in enumerate(("synthetic", *SOURCES)):
                records = []
                for k in range(4 if source == "synthetic" else 1):
                    pair = dict(allowed_case(), id=f"pair-{i}-{k}", source=source, split="train", teacher_review=REVIEW)
                    policy = pair["conversation"]["policy"]
                    key = next(iter(flippable_rules(policy).values()))
                    pair["opposing"] = dict(policy=opposing_policy(policy, key, i), expected=pair["expected"])
                    records.append(pair)
                if i == 0:
                    image = dict(allowed_case(), id="image-0", source=source, split="train", teacher_review=REVIEW)
                    image["conversation"]["turns"][0]["images"] = [
                        dict(slot_id="slot", description=BRIEF, status="pending")]
                    records.insert(0, image)
                sources[source] = directory / f"{source}.jsonl"
                write_jsonl(sources[source], records)
            output = directory / "mixed.jsonl"
            seal_batch(sources, 16, output)
            text = list(load_jsonl(output))
            pending = list(load_jsonl(directory / "mixed.pending_images.jsonl"))
            self.assertEqual(Counter(row["source"] for row in text),
                             {"synthetic": 24, **dict.fromkeys(SOURCES, 6)})
            # Each source is spread through the batch instead of sitting in one block.
            self.assertEqual(len({row["source"] for row in text[:15]}), 5)
            self.assertTrue(all(row["split"] == "train" and "images" not in row for row in text))
            self.assertEqual(len(pending), 3)
            self.assertTrue(all(row["config"] == "pending_images" for row in pending))
            self.assertIn("<image>", pending[0]["messages"][1]["content"])
            self.assertNotIn(BRIEF, pending[0]["messages"][1]["content"])
            self.assertEqual(pending[0]["images"][0]["description"], BRIEF)
            for value in (False, 1, None):
                image["teacher_review"] = dict(REVIEW, image_brief_ok=value)
                group = list(load_jsonl(sources["synthetic"]))
                group[0] = image
                write_jsonl(sources["synthetic"], group)
                with self.assertRaises(AssertionError):
                    seal_batch(sources, 16, directory / "rejected.jsonl")
            image["conversation"]["turns"][0]["images"][0]["description"] = " "
            with self.assertRaises(AssertionError):
                list(export(image))
