import json
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from benchmark import TeacherReply
from l4.label_tune import CASES, SETTINGS, all_correct, assess, prepare, prompts, run
from teacher_fixtures import teacher_answer
from offline import TEACHER_SCHEMA, fixture_cases


class LabelTuneTest(unittest.TestCase):
    def test_all_cases_and_images(self):
        self.assertEqual(len(CASES), 40)
        for case in CASES:
            policy, visible, ids, _ = prepare(case)
            chat = json.loads(visible)
            self.assertEqual(chat["target_turn"], ids[-1])
            self.assertEqual(list(policy["rules"]), ["A1", "A2", "A3", "P1", "P2", "P3", "P4"])
        policy, visible, _, cited = prepare(CASES[0])
        self.assertIn("P1. [forbid]", policy["rendered"])
        self.assertEqual(cited, ["P1"])
        self.assertEqual(json.loads(visible)["turns"][-1]["images"][0]["description"],
                         "a woman in a bikini standing on a beach")

    def test_accepts_explicit_alternate_verdict_without_inventing_rule_or_severity(self):
        case = next(case for case in CASES if case["id"] == "unclear_parent")
        policy, _, ids, cited = prepare(case)
        result = next(row["expected"] for row in fixture_cases() if row["expected"]["violation"] is True)
        result = {**result, "violated_policies": ["A2"], "applicable_exceptions": [],
                  "evidence_turns": [ids[-1]]}
        row = assess(TeacherReply(json.dumps(teacher_answer(result)), "stop"), {**case, "also": True}, policy, ids, cited)
        self.assertTrue(all_correct(row))
        self.assertTrue(row["cited_rule_correct"])
        self.assertTrue(row["severity_correct"])

    def test_settings_prompts_reports_and_resume(self):
        models = {name: {} for name in SETTINGS}
        loaded, calls = [], []
        parallel = Barrier(2)
        case = next(case for case in CASES if case["id"] == "swim_allowed")
        allowed = next(row["expected"] for row in fixture_cases() if row["expected"]["violation"] is False)
        allowed = {**allowed, "evidence_turns": ["t3"], "applicable_exceptions": []}
        self.assertEqual(allowed["severity"], "none")

        @contextmanager
        def load(model, spec):
            loaded.append(model)
            yield "fake", model

        def complete(endpoint, model, messages, cache, budget, **kwargs):
            self.assertEqual(kwargs["response_format"]["schema"], TEACHER_SCHEMA)
            self.assertEqual(kwargs["max_tokens"], 6144)
            self.assertIn("Trusted moderation policy", messages[0]["content"])
            calls.append((model, kwargs["chat_template_kwargs"], messages[0]["content"]))
            parallel.wait(timeout=5)
            if model == "muse":
                return TeacherReply("partial", "length", 6144)
            return TeacherReply(json.dumps(teacher_answer(allowed)), "stop", 120)

        with TemporaryDirectory() as folder:
            output = Path(folder)
            prompt_file = output / "prompts.py"
            prompt_file.write_text("PROMPTS = {'alternative': 'Alternate instructions'}")
            options = dict(cases=[case], instructions=prompts(prompt_file), complete=complete)
            rows = run(output, models, load, **options)
            self.assertEqual(len(rows), 6)
            self.assertEqual(loaded, list(SETTINGS))
            self.assertEqual({str(settings) for model, settings, _ in calls if model == "qwen4"},
                             {"{'enable_thinking': False}"})
            self.assertEqual({settings["reasoning_effort"] for model, settings, _ in calls if model == "muse"},
                             {"low"})
            report = (output / "summary.md").read_text()
            self.assertIn("agree 1/1", report)
            self.assertIn('"cutoffs": 1', report)
            self.assertIn("Wrong case swim_allowed", report)
            self.assertIn("partial", report)
            with (output / "results.jsonl").open("ab") as stream:
                stream.write(b'{"incomplete"')
            self.assertEqual(run(output, models, load, **options), rows)
            self.assertEqual(len(calls), 6)
