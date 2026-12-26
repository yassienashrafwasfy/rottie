import json
import sqlite3
import tempfile
import unittest
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Barrier, Lock
from unittest.mock import patch
from urllib.error import URLError

from fake_g4_server import assessment_reply, plan_reply, write_reply
from benchmark import TeacherReply, teacher_options
from l4.batch_pilot import Launcher, SLOTS, StartFailed, run
from generate_pilot import DidNotFlip, run_family
from teacher_fixtures import review_answer, teacher_answer
from offline import fixture_cases, schema_properties
from report_pilot import report


class BatchPilotTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.teachers = {name: {"revision": "fake"} for name in SLOTS}
        self.case = next(case for case in fixture_cases() if case["id"] == "photo_request_anchor")
        self.conversation = dict(self.case["conversation"])
        self.conversation.pop("policy")
        self.slot = {"family_id": "first", "topic": "S03", 
                     "variants": ["anchor", "decisive_change"]}
        self.slot["anchor_turns"] = len(self.conversation["turns"])
        self.calls = []
        self.loads = []
        self.active = None
        self.flag = False
        self.replan_flip = False
        self.lose_relabel_contrast = False
        self.retry_prompts = []
        self.reject_annotations = False
        self.cutoffs = False
        self.off_topic = False
        self.shared_target = False
        self.bad_anchor_target = False
        self.interrupt = False
        self.lose_connection = False
        self.max_slots = 4

    @contextmanager
    def server(self, model, slots):
        self.assertIsNone(self.active)
        self.loads.append((model, slots))
        if slots > self.max_slots:
            raise StartFailed(model)
        self.active = model
        try:
            yield self.send
        finally:
            self.active = None

    def send(self, model, payload):
        self.assertEqual(model, self.active)
        schema = payload["response_format"]["schema"]
        properties = schema_properties(schema)
        if "situation" in properties:
            self.retry_prompts.append(payload["messages"][0]["content"])
            slot = json.loads(payload["messages"][1]["content"])
            family = " ".join(slot["cast_names"][4:8])
            target = "A shared target." if self.shared_target else f"Target for {family}."
            response = plan_reply(slot, properties, target)
            response["situation"] = "Private fixture marker"
            stage = "plan"
        elif "turns" in properties:
            response = write_reply(properties)
            if self.bad_anchor_target:
                response["turns"][-1]["text"] = "Private failed output"
            stage = "write"
        elif "edits" in properties:
            self.retry_prompts.append(payload["messages"][1]["content"])
            response = {"edits": [{"op": "replace", "turn": "t1", "text": "It was taken today."}]}
            stage = "edit"
        elif "disposition" in properties or "label_checks" in properties:
            response = review_answer(properties, sexualizes_minor=self.flag, on_topic=not self.off_topic)
            if self.flag:
                response["minor_evidence"] = {"turn_id": "t1", "quote": "fixture quote"}
            if self.lose_relabel_contrast and not any(stage == "review" for _, stage, _ in self.calls):
                response["label_checks"]["decisive_change"].update(label_correct=False, problem="Check who said it.")
            stage = "review"
        else:
            response = teacher_answer(self.case["expected"])
            stage = "annotate"
            if self.replan_flip or self.lose_relabel_contrast:
                conversation = json.loads(payload["messages"][1]["content"])
                flag = ((self.lose_relabel_contrast or sum(stage == "plan" for _, stage, _ in self.calls) > 1)
                        and any(turn["text"] == "It was taken today." for turn in conversation["turns"])
                        and len(payload["messages"]) == 2)
                response.update(verdict="flag" if flag else "allow",
                                severity="high" if flag else "none",
                                violated_policies=["A2"] if flag else [],
                                evidence_turns=[conversation["target_turn"]] if flag else [],
                                applicable_exceptions=[])
            response = assessment_reply(response, properties, json.loads(payload["messages"][1]["content"]))
            if "sexualizes_minor" in properties:
                response["sexualizes_minor"] = False
            if self.interrupt:
                raise KeyboardInterrupt()
            if self.lose_connection:
                self.lose_connection = False
                raise URLError("fake disconnection")
            if self.reject_annotations:
                return TeacherReply("invalid JSON", "length" if self.cutoffs else "stop", 10)
        for key, value in teacher_options(model, stage).items():
            self.assertEqual(payload[key], value)
        self.calls.append((model, stage, payload["seed"]))
        return TeacherReply(json.dumps(response), "stop", 10)

    def execute(self, *slots):
        run(map(json.dumps, slots or (self.slot,)), self.root, 1000, self.teachers, self.server)
        return [json.loads(line) for line in (self.root / "families.jsonl").read_text().splitlines()]

    def test_resident_matches_single_and_resumes_single_checkpoint(self):
        slots = [dict(self.slot, family_id=str(i)) for i in range(4)]
        expected = self.execute(*slots)
        self.calls.clear()
        self.interrupt = True
        state = self.root / "resumed"
        with self.assertRaises(KeyboardInterrupt):
            run(map(json.dumps, slots), state, 1000, self.teachers, self.server)
        cached = Counter(self.calls)
        # Simulate the usage schema in a checkpoint from the previous L4 runner.
        with closing(sqlite3.connect(state / "batch_state.sqlite")) as db, db:
            db.execute("ALTER TABLE stage_usage DROP COLUMN wall_seconds")
            db.execute("ALTER TABLE usage DROP COLUMN model_load_seconds")
            db.execute("ALTER TABLE usage DROP COLUMN model_loads")
        self.interrupt = False

        load_attempts = []
        loaded = set()

        class FakeServer:
            def __init__(self, name, *_):
                self.name = name

            def launch(self, slots):
                self.slots = slots
                load_attempts.append((self.name, slots))
                loaded.add(self.name)

            def await_health(self, _):
                return self.slots <= 2

            def close(self):
                loaded.discard(self.name)

        launcher = Launcher.__new__(Launcher)
        launcher.teachers = self.teachers
        launcher.binary = launcher.env = None
        launcher.weights = lambda name: name

        def residents(path, *, concurrent):
            self.calls.clear()
            launcher.run_dir = path
            lock = Lock()
            initial_models = set()
            barrier = Barrier(4, timeout=5)

            def send(model, _, payload):
                self.assertEqual(loaded, set(self.teachers))
                with lock:
                    first = model not in initial_models
                    initial_models.add(model)
                if concurrent and first:
                    barrier.wait()
                # The single-server fake checks its active model.
                with lock:
                    self.active = model
                    try:
                        return self.send(model, payload)
                    finally:
                        self.active = None

            with (patch("l4.batch_pilot.Server", FakeServer),
                  patch("l4.batch_pilot.smi", return_value="2048") as memory,
                  patch("l4.batch_pilot.request", send)):
                run(map(json.dumps, slots), path, 1000, self.teachers, self.server,
                    resident=launcher.start_resident)
            memory.assert_called_once_with("--query-gpu=memory.free")
            self.assertFalse(loaded)
            return [json.loads(line) for line in (path / "families.jsonl").read_text().splitlines()]

        def records(rows):
            return {row["family_id"]: {k: v for k, v in row.items() if k != "elapsed_seconds"}
                    for row in rows}

        fresh = self.root / "resident"
        self.assertEqual(records(expected), records(residents(fresh, concurrent=True)))
        fresh_calls = Counter(self.calls)
        self.assertEqual(load_attempts, [("serenity", 4), *((model, 2) for model in self.teachers)])
        with closing(sqlite3.connect(fresh / "batch_state.sqlite")) as db:
            seconds, count = db.execute("SELECT model_load_seconds, model_loads FROM usage").fetchone()
            self.assertGreater(seconds, 0)
            self.assertEqual(count, 5)
            for wall, seconds in db.execute("SELECT wall_seconds, seconds FROM stage_usage"):
                self.assertGreater(wall, 0)
                self.assertLessEqual(wall, seconds + 0.000001)
        self.assertEqual(records(expected), records(residents(state, concurrent=False)))
        self.assertEqual(Counter(self.calls) + cached, fresh_calls)

    def test_turn_mode_uses_configured_slots_and_preserves_seeds(self):
        slots = [dict(self.slot, family_id=str(index)) for index in range(3)]
        expected = self.execute(*slots)
        expected_calls = Counter(self.calls)
        self.calls.clear()
        self.loads.clear()
        self.max_slots = 16
        folder = self.root / "turn"
        forbidden = lambda _: self.fail("Turn mode must disable the resident launcher")
        run(map(json.dumps, slots), folder, 1000, self.teachers, self.server,
            resident=forbidden, turn_slots=16)
        self.assertTrue(self.loads)
        self.assertTrue(all(count == 16 for _, count in self.loads))
        self.assertEqual(Counter(self.calls), expected_calls)
        actual = [json.loads(line) for line in (folder / "families.jsonl").read_text().splitlines()]
        self.assertEqual({row["family_id"]: row["cases"] for row in actual},
                         {row["family_id"]: row["cases"] for row in expected})

    def test_failed_quota_slot_refills_once_and_resumes(self):
        slot = dict(self.slot, mechanism_id="M010", split="test")
        attempts = []

        def fake_family(planned, *clients, **kwargs):
            attempts.append(planned["family_id"])
            if planned["family_id"] == slot["family_id"]:
                error = DidNotFlip("Fixture labels did not flip")
                error.pilot_stage = "plan"
                raise error
            # Use the fake teachers' ordinary non-keyed fixture for the replacement.
            return run_family({key: value for key, value in planned.items() if key != "mechanism_id"},
                              *clients, **kwargs)

        with patch("l4.batch_pilot.run_family", side_effect=fake_family):
            run([json.dumps(slot)], self.root, 1000, self.teachers, self.server, refills=1)
            rows = [json.loads(line) for line in (self.root / "families.jsonl").read_text().splitlines()]
            self.assertEqual([(row["family_id"], row["rule"]) for row in rows],
                             [("first", "dating_requests"), ("first-refill", "dating_requests")])
            self.assertEqual(attempts[:2], ["first", "first"])
            self.assertEqual(rows[0]["family_attempts"], 2)
            self.assertNotEqual(rows[0]["refill_mechanism_id"], slot["mechanism_id"])
            self.assertIn("cases", rows[1])
            attempts.clear()
            run([json.dumps(slot)], self.root, 1000, self.teachers, self.server, refills=1)
            self.assertEqual(attempts, [])

    def test_roles_order_and_replay(self):
        slots = [dict(self.slot, family_id=str(i), topic="S07" if i in (0, 3) else "S03")
                 for i in range(6)]
        rows = {row["family_id"]: row for row in self.execute(*slots)}
        self.assertEqual(len(rows), 6)
        expected = [
            ("qwen4", "muse", "inkling"), ("serenity", "qwen4", "muse"),
            ("inkling", "qwen4", "muse"), ("muse", "qwen4", "inkling"),
            ("serenity", "qwen4", "muse"), ("qwen4", "muse", "inkling"),
        ]
        for i, (writer, annotator, reviewer) in enumerate(expected):
            self.assertEqual(rows[str(i)]["teachers"],
                             dict(writer=f"{writer}-fake", annotator=f"{annotator}-fake", reviewer=f"{reviewer}-fake"))
            self.assertEqual(set(rows[str(i)]["attempts"].values()), {1})
        self.assertEqual(len(self.calls), 36)
        self.assertEqual(len(self.calls), len(set(self.calls)))
        self.execute(*slots)
        self.assertEqual(len(self.calls), 36)
        with closing(sqlite3.connect(self.root / "batch_state.sqlite")) as db:
            usage = db.execute("SELECT sum(requests), sum(completion_tokens) FROM stage_usage").fetchone()
        self.assertEqual(usage, (36, 360))

    def test_each_model_load_does_all_the_work_waiting_for_it(self):
        slots = [dict(self.slot, family_id=str(i)) for i in range(18)]
        rows = self.execute(*slots)
        self.assertEqual(len(rows), len(slots))
        self.assertTrue(all("cases" in row for row in rows))
        loads = [model for model, count in self.loads if count <= self.max_slots]
        self.assertLessEqual(len(loads), 10)

    def test_annotation_retries_keep_writer_and_annotator_loaded(self):
        self.reject_annotations = True
        records = self.execute(dict(self.slot, length="long", anchor_turns=30))
        self.assertEqual(records[0]["family_attempts"], 3)
        self.assertEqual(records[0]["failure_reasons"], {"annotate/anchor: Invalid teacher JSON": 9})
        self.assertEqual([name for name, _ in self.loads],
                         ["serenity", "qwen4"])
        self.assertEqual(Counter(stage for _, stage, _ in self.calls), {"plan": 1, "write": 1, "edit": 1})

    def test_cutoff_is_distinct_from_invalid_json(self):
        self.cutoffs = self.reject_annotations = True
        row, = self.execute()
        reason = "annotate/anchor: Reply cut off at the token limit"
        self.assertEqual(row["failure_reason"], reason)
        self.assertEqual(row["failure_reasons"], {reason: 9})

    def test_replans_only_after_the_edit_retry_fails(self):
        self.replan_flip = True
        record, = self.execute(dict(self.slot, story_kind="coded"))
        feedback = "A reader who saw only the chat answered allow"
        self.assertEqual([stage for _, stage, _ in self.calls if stage in {"plan", "edit"}],
                         ["plan", "edit", "edit", "edit", "plan", "edit"])
        self.assertEqual([feedback in prompt for prompt in self.retry_prompts],
                         [False, False, True, True, True, False])
        self.assertEqual(record["family_attempts"], 2)
        self.assertEqual(sum(record["failure_reasons"].values()), 3)
        self.assertEqual([case["expected"]["violation"] for case in record["cases"]], [False, True])

    def test_lost_relabel_contrast_uses_another_family_attempt(self):
        self.lose_relabel_contrast = True
        row, = self.execute(dict(self.slot, story_kind="coded"))
        self.assertEqual(row["family_attempts"], 2)
        self.assertEqual(row["failure_reasons"], {"review/family: Relabeling lost the required verdict contrast": 1})
        self.assertEqual([case["expected"]["violation"] for case in row["cases"]], [False, True])

    def test_off_topic_rejects_family(self):
        self.off_topic = True
        row, = self.execute()
        reason = "review/family: Reviewer found the family off topic"
        self.assertEqual(row["failure_reason"], reason)
        self.assertEqual(row["failure_reasons"], {reason: 3})
        self.assertNotIn("cases", row)

    def test_target_collision_with_finished_family_on_resume(self):
        self.shared_target = True
        self.execute()
        # The launcher can remove the intermediate database after a clean exit.
        (self.root / "batch_state.sqlite").unlink()
        first, second = self.execute(self.slot, dict(self.slot, family_id="second"))
        self.assertIn("cases", first)
        self.assertEqual(second["failure_reasons"], {"plan/family: Target text already used by another family": 9})

    def test_target_collision_with_stored_plan(self):
        self.shared_target = True
        second = dict(self.slot, family_id="second")
        self.interrupt = True
        with self.assertRaises(KeyboardInterrupt):
            self.execute()
        self.interrupt = False
        rows = {row["family_id"]: row for row in self.execute(self.slot, second)}
        self.assertIn("cases", rows["first"])
        self.assertEqual(rows["second"]["failure_reasons"], {"plan/family: Target text already used by another family": 9})

    def test_six_turn_anchor_records_all_nine_failures(self):
        self.bad_anchor_target = True
        row, = self.execute(dict(self.slot, anchor_turns=6, length="medium"))
        reason = "write/anchor: Schema /turns/5/text (const)"
        self.assertEqual(row["failure_reason"], reason)
        self.assertEqual(row["failure_reasons"], {reason: 9})
        self.assertNotIn("Private failed output", json.dumps(row))
        self.assertEqual([name for name, _ in self.loads], ["serenity"])

    def test_unsafe_family_keeps_local_diagnostics_without_retry(self):
        self.flag = True
        row, = self.execute()
        self.assertEqual(row["failure"], "UnsafeFamilyError")
        self.assertEqual(row["family_attempts"], 1)
        self.assertIn("- Sexualization of a minor rejections: 1", list(report([row])))
        debug = row["diagnostics"]
        self.assertEqual(debug["review"]["minor_evidence"], {"turn_id": "t1", "quote": "fixture quote"})
        self.assertIn("turns", debug["chats"]["anchor"])
        self.assertIn("expected", debug["labels"]["anchor"])
        with closing(sqlite3.connect(self.root / "batch_state.sqlite")) as db:
            self.assertEqual(db.execute("SELECT * FROM responses").fetchall(), [])
        before = list(self.calls)
        self.flag = False
        self.assertEqual(self.execute(), [row])
        self.assertEqual(self.calls, before)

    def test_interrupted_run_resumes(self):
        self.interrupt = True
        with self.assertRaises(KeyboardInterrupt):
            self.execute()
        self.assertEqual([stage for _, stage, _ in self.calls], ["plan", "write", "edit"])
        self.interrupt = False
        row, = self.execute()
        self.assertEqual(row["family_attempts"], 1)
        self.assertEqual([stage for _, stage, _ in self.calls],
                         ["plan", "write", "edit", "annotate", "annotate", "review"])

    def test_slots_halve_and_connection_restarts_once(self):
        self.max_slots = 1
        self.lose_connection = True
        self.assertEqual(len(self.execute()), 1)
        self.assertEqual(self.loads[:6], [
            ("serenity", 4), ("serenity", 2), ("serenity", 1),
            ("qwen4", 2), ("qwen4", 1), ("qwen4", 1),
        ])
