import json
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import contextmanager
from threading import Barrier, Event
from unittest.mock import Mock, patch
import unittest
from copy import deepcopy
from pathlib import Path
from urllib.error import HTTPError, URLError

import benchmark
import writer_smoke
from export_reviewed import release_rows, safe_family
from jsonschema import Draft202012Validator

from benchmark import ASSESSMENT_SCHEMA, TEACHER_SCHEMA, annotation_messages
from generate_pilot import main as generate, resume_output, run_family
from fake_g4_server import assessment_reply
from teacher_fixtures import synthetic_review, teacher_answer
from counterfactual import story_names
from offline import schema_properties
from offline import verdict as decision, ROOT, export, fixture_cases, visible_conversation
from plan_pilot import PILOT, pilot_schedule
from report_pilot import report
from teacher_cache import complete_cached
from smoke_g4 import main as smoke


def _run_family_v2(*args, **kwargs):
    return run_family(*args, assessment_version=2, **kwargs)


def planned_cast(conversation, family="test"):
    names = list(dict.fromkeys(turn["speaker"] for turn in conversation["turns"]))
    replacements = dict(zip(names, story_names(family)))
    for turn in conversation["turns"]:
        turn["speaker"] = replacements[turn["speaker"]]
    return {"cast": [dict(name=name, role="Discuss the photo")
                     for name in story_names(family)[:max(2, len(names))]],
            "target_speaker": conversation["turns"][-1]["speaker"], "affected_speaker": None,
            "situation": "Friends discuss photos.", "changed_fact": "The photos are private.",
            "unrelated_change": "They meet tomorrow."}


def notebook_stage():
    notebook = Path(__file__).resolve().parents[1] / "english_conversation_moderation.ipynb"
    return next(
        "".join(cell["source"]) for cell in json.loads(notebook.read_text())["cells"]
        if "# Begin embedded project\n" in cell["source"]
    )


class PipelineTests(unittest.TestCase):
    def test_smoke_commands_send_model_options_and_response_format(self):
        for model in ("serenity-revision", "inkling-revision"):
            argv = ["smoke", "--endpoint", "unused", "--model", model,
                    "--cache", "unused", "--request-budget", "1"]
            for module in (benchmark, writer_smoke):
                with self.subTest(module=module.__name__, model=model), patch("sys.argv", argv), patch(
                    "builtins.print"
                ) as output, patch.object(module, "chat_complete") as complete:
                    case = next(case for case in fixture_cases() if case["id"] == "photo_request_anchor")
                    conversation = deepcopy(case["conversation"])
                    conversation.pop("policy", None)
                    if module is writer_smoke:
                        conversation["turns"][-1].pop("reply_to", None)
                    complete.return_value = json.dumps(conversation)
                    module.main()
                    options = complete.call_args.kwargs
                    self.assertEqual(options["response_format"]["type"], "json_schema")
                    schema = options["response_format"]["schema"]
                    if module is benchmark:
                        self.assertEqual(schema, TEACHER_SCHEMA)
                        self.assertEqual(options["max_tokens"], 6144 if model.startswith("inkling") else 2048)
                        self.assertEqual(options.get("chat_template_kwargs"),
                                         {"reasoning_effort": "low"} if model.startswith("inkling") else None)
                    else:
                        self.assertEqual(options["max_tokens"], 7168 if model.startswith("inkling") else 3072)
                        self.assertEqual(options.get("chat_template_kwargs"),
                                         {"reasoning_effort": "low"} if model.startswith("inkling") else None)
                        self.assertNotIn("policy_id", schema["properties"])
                        self.assertEqual(schema["properties"]["target_turn"], {"const": "t2"})
                        turns = schema["properties"]["turns"]
                        self.assertEqual((turns["minItems"], turns["maxItems"]), (2, 2))
                        prompt = complete.call_args.args[2][0]["content"]
                        for phrase in ("t1, t2", "The last turn is the target", "exactly target_text"):
                            self.assertIn(phrase, prompt)
                        self.assertTrue(json.loads(output.call_args.args[0])["valid_fixed_target"])
                        conversation["target_turn"] = writer_smoke.TARGET
                        complete.return_value = json.dumps(conversation)
                        module.main()
                        self.assertFalse(json.loads(output.call_args.args[0])["valid_fixed_target"])

    def test_chat_complete_sends_template_options(self):
        with patch("benchmark.complete_cached",
                   return_value='{"content":"{}","finish_reason":"stop","completion_tokens":12}') as cache:
            reply = benchmark.chat_complete("unused", "inkling", [], "unused", 1,
                                            chat_template_kwargs={"reasoning_effort": "low"})
            self.assertEqual(reply, benchmark.TeacherReply("{}", "stop", 12))
            self.assertEqual(cache.call_args.args[2]["payload"]["chat_template_kwargs"],
                             {"reasoning_effort": "low"})
            benchmark.chat_complete("unused", "inkling", [], "unused", 1)
            self.assertNotIn("chat_template_kwargs", cache.call_args.args[2]["payload"])

    def test_missing_finish_reason_uses_completion_count_for_invalid_json(self):
        reply = benchmark.TeacherReply("{", completion_tokens=128)
        with self.assertRaises(benchmark.ReplyCutOff):
            benchmark.parse_teacher_json(reply, max_tokens=128)
        with self.assertRaises(json.JSONDecodeError):
            benchmark.parse_teacher_json(reply, max_tokens=129)
        with self.assertRaises(json.JSONDecodeError):
            benchmark.parse_teacher_json(benchmark.TeacherReply("{", "stop", 128), max_tokens=128)

    def test_long_anchor_requires_seeded_earlier_reply(self):
        case = fixture_cases()[0]
        target = case["conversation"]["turns"][-1]["text"]
        slot = {"family_id": "long-fixture", "length": "long", "anchor_turns": 20,
                "variants": ["anchor"]}
        plan = {**planned_cast({"turns": [{"speaker": name} for name in "ABC"]}, slot["family_id"]),
                "target_text": target}

        def run(seed):
            schemas = []

            def writer(messages, *, response_format, **options):
                schema = response_format["schema"]
                if "turns" not in schema["properties"]:
                    return json.dumps(plan)
                schemas.append(schema)
                items = schema["properties"]["turns"]
                self.assertEqual((items["minItems"], items["maxItems"]), (20, 20))
                self.assertNotIn("items", items)
                positions = [index for index, turn in enumerate(items["prefixItems"])
                             if "reply_to" in turn["required"]]
                self.assertEqual(len(positions), 4)
                turns = [{"id": f"t{n}", "speaker": plan["cast"][n % 3]["name"], "text": "Hiking photo"}
                         for n in range(1, 21)]
                turns[-1]["text"] = target
                turns[-1]["speaker"] = plan["target_speaker"]
                for position in positions:
                    earlier_ids = [f"t{n}" for n in range(max(1, position - 7), position + 1)]
                    self.assertGreaterEqual(position, 2)
                    self.assertEqual(items["prefixItems"][position]["properties"]["reply_to"]["enum"], earlier_ids)
                    if len(schemas) > 1:
                        turns[position]["reply_to"] = earlier_ids[-1] if len(schemas) == 3 else turns[position]["id"]
                return json.dumps(dict(target_turn="t20", turns=turns))

            def annotate(messages, **options):
                turns = json.loads(messages[1]["content"])["turns"]
                return json.dumps(teacher_answer({**case["expected"], "evidence_turns": [turns[-1]["id"]]}))

            result = _run_family_v2(
                slot, writer, annotate,
                Mock(side_effect=synthetic_review),
                family_seed=seed,
            )
            self.assertEqual(result["attempts"]["write:anchor"], 3)
            self.assertEqual(schemas, [schemas[0]] * 3)
            self.assertEqual(result["cases"][0]["expected"]["evidence_turns"], ["t20"])
            return position_for_schema(schemas[0])

        def position_for_schema(schema):
            return next(index for index, turn in enumerate(schema["properties"]["turns"]["prefixItems"])
                        if "reply_to" in turn["required"])

        first = run(0)
        self.assertEqual(run(0), first)
        self.assertGreater(len({first, *(run(seed) for seed in range(1, 4))}), 1)

    def test_export_modes_agree(self):
        for case in fixture_cases():
            Draft202012Validator(ASSESSMENT_SCHEMA).validate(case["expected"])
            rows = list(export(case))
            self.assertEqual([row["mode"] for row in rows], ["fast", "standard", "thinking"])
            answers = [row["messages"][-1]["content"] for row in rows]
            verdict = decision(case["expected"])
            self.assertEqual(answers[0], verdict)
            self.assertTrue(all(decision(json.loads(answer)) == verdict for answer in answers[1:]))

    def test_hidden_attachments_and_future_turns(self):
        conversation = deepcopy(fixture_cases()[0]["conversation"])
        target = conversation["turns"][-1]
        target["attachment_ids"] = ["private-id"]
        target["image_prompt"] = "private description"
        before = visible_conversation(conversation)
        target["attachment_ids"] = ["another-private-id"]
        target["image_prompt"] = "different description"
        conversation["turns"].append({"id": "future", "speaker": "A", "text": "Future turn"})
        self.assertEqual(before, visible_conversation(conversation))
        self.assertIn("[attachment unavailable]", before)
        self.assertNotIn("private-id", before)

    def test_schedule_counts(self):
        pilot = list(pilot_schedule(314))
        self.assertEqual(pilot, list(pilot_schedule(314)))
        self.assertEqual(len(pilot), 250)
        # Everyday stories have only an anchor, and half of the keyed families have no evidence_removal.
        self.assertEqual(sum(len(row["variants"]) for row in pilot),
                         1000 - 3 * sum(row["story_kind"] == "everyday" for row in pilot)
                         - sum(row["variants"] == ["anchor", "decisive_change", "invariance_control"] for row in pilot))
        self.assertEqual({row["topic"] for row in pilot}, {*(f"S{i:02d}" for i in range(1, 21)), "everyday"})
        self.assertEqual({row["family_type"] for row in pilot
                          if row["topic"] == "S07" and row["story_kind"] != "hard_negative"},
                         {"Safeguarding and support"})
        self.assertEqual(Counter(row["length"] for row in pilot),
                         {"single": 25, "short": 63, "medium": 87, "long": 75})
        for row in pilot:
            limits = PILOT["lengths"][row["length"]]
            self.assertLessEqual(limits["min_turns"], row["anchor_turns"])
            self.assertLessEqual(row["anchor_turns"], limits["max_turns"])
        for rotation in range(4):
            lengths = Counter(row["length"] for row in pilot[rotation::4])
            for length, limits in PILOT["lengths"].items():
                self.assertAlmostEqual(lengths[length] / len(pilot[rotation::4]), limits["share"] / 100,
                                       delta=0.025)
        release = list(pilot_schedule(314, release=True))
        # The release stops at what the authored situations support.
        self.assertLess(3 * sum(len(row["variants"]) for row in release), 1_000_002)

    def test_annotator_prompt_has_taxonomy(self):
        prompt = annotation_messages(fixture_cases()[0]["conversation"]["policy"], "{}")[0]["content"]
        taxonomy = json.loads((ROOT / "configs/taxonomy.json").read_text())
        for topic in taxonomy["topics"]:
            self.assertIn(f"{topic['id']}: {topic['focus']}", prompt)

    def test_family_retries_invalid_output_without_retrying_disagreement(self):
        case = next(case for case in fixture_cases() if case["id"] == "photo_request_anchor")
        conversation = dict(case["conversation"])
        conversation.pop("policy")
        slot = {
            "family_id": "test", "topic": "S03", 
            "length": "short", "anchor_turns": len(conversation["turns"]), "style": "plain",
            "variants": ["anchor", "decisive_change"],
        }
        target = conversation["turns"][-1]
        plan = {**planned_cast(conversation), "target_text": target["text"]}
        target.pop("reply_to", None)
        wrong_length = dict(conversation, turns=[{key: target[key] for key in ("id", "speaker", "text")}])
        writer = Mock(side_effect=[
            "bad JSON", "```json\n" + json.dumps(plan) + "\n```",
            json.dumps(wrong_length), json.dumps(conversation), json.dumps(wrong_length), '{"edits":[{"op":"replace","turn":"t1","text":"Another view of the trail?"}]}',
        ])
        annotator = Mock(return_value=json.dumps(teacher_answer(case["expected"])))
        reviewer = Mock(side_effect=lambda *args, **options:
                        synthetic_review(*args, **options) if reviewer.call_count > 1 else "bad JSON")
        result = _run_family_v2(slot, writer, annotator, reviewer)
        self.assertEqual(result["attempts"], {
            "plan": 2, "write:anchor": 2, "annotate:anchor": 1,
            "edit:decisive_change": 2, "annotate:decisive_change": 1, "review": 2,
        })
        self.assertNotEqual(result["cases"][-1]["conversation"]["turns"], conversation["turns"])
        self.assertEqual(result["cases"][-1]["conversation"]["policy"], result["cases"][0]["conversation"]["policy"])
        anchor = writer.call_args_list[2].kwargs["response_format"]["schema"]["properties"]
        variant = writer.call_args.kwargs["response_format"]["schema"]["properties"]
        self.assertNotIn("policy_id", anchor)
        self.assertEqual(anchor["target_turn"], {"const": "t2"})
        self.assertEqual(set(variant), {"edits"})
        self.assertNotIn("relations", result)
        self.assertEqual(annotator.call_count, 2)
        self.assertEqual(reviewer.call_count, 2)
        self.assertNotIn("expected_verdict", reviewer.call_args.args[0][1]["content"])
        self.assertEqual(reviewer.call_args.kwargs["temperature"], 0)
        self.assertEqual(reviewer.call_args.kwargs["response_format"]["type"], "json_schema")
        for first, retry in (writer.call_args_list[:2], writer.call_args_list[2:4]):
            self.assertNotEqual(first.kwargs["seed"], retry.kwargs["seed"])
            self.assertEqual(first.kwargs["response_format"]["type"], "json_schema")
            self.assertEqual(first.kwargs["temperature"], 0.9)
        self.assertEqual(annotator.call_args.kwargs["temperature"], 0)
        self.assertIn("| short | 1 | 0 | 2 |", list(report([result])))

    def test_invalid_json_retry_cap(self):
        attempts = {}
        client = Mock(return_value="bad JSON")
        with self.assertRaises(json.JSONDecodeError):
            _run_family_v2({"family_id": "broken"}, client, None, None, attempts=attempts)
        self.assertEqual(attempts, {"plan": 3})
        self.assertEqual(len({call.kwargs["seed"] for call in client.call_args_list}), 3)

    def test_export_excludes_rejection(self):
        case = deepcopy(next(c for c in fixture_cases() if decision(c["expected"]) == "allow"))
        variant = case["id"].removeprefix(case["family_id"] + "-")
        for verdict, disposition, agree in (
            ("flag", "accept", True), ("allow", "reject", False), ("allow", "accept", True),
        ):
            family = {
                "family_id": case["family_id"], "cases": [case],
                "plan": {"variants": {variant: {"expected_verdict": verdict}}},
                "teacher_review": {"disposition": disposition, "sexualizes_minor": False, "on_topic": True, "image_brief_ok": True, "fits_brief": True, "language_ok": True, "target_speaker_fits": True},
            }
            if agree:
                self.assertEqual([row["models_agree"] for row in release_rows([family], 314)], [True] * 3)
            else:
                with self.assertRaisesRegex(ValueError, "required safety"):
                    list(release_rows([family], 314))
        del family["teacher_review"]["sexualizes_minor"]
        with self.assertRaisesRegex(ValueError, "required safety"):
            list(release_rows([family], 314))

    def test_export_stops_at_failed_schedule_slot(self):
        case = deepcopy(next(c for c in fixture_cases() if decision(c["expected"]) == "allow"))
        case["id"] = f"{case['family_id']}-anchor"
        slot = {"family_id": case["family_id"], "variants": ["anchor"]}
        family = {
            "family_id": case["family_id"], "cases": [case],
            "plan": {"variants": {slot["variants"][0]: {"expected_verdict": "allow"}}},
            "teacher_review": {"disposition": "accept", "sexualizes_minor": False, "on_topic": True, "image_brief_ok": True, "fits_brief": True, "language_ok": True, "target_speaker_fits": True},
        }
        failed = {"family_id": "failed", "failure": "ValueError"}
        rows = release_rows([failed, family], 314, schedule=[slot, failed])
        self.assertEqual([next(rows)["models_agree"] for _ in range(3)], [True] * 3)
        with self.assertRaisesRegex(ValueError, "failed.*Rerun generation"):
            next(rows)

    def test_resume_recovers_partial_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "families.jsonl"
            first = b'{"family_id":"complete","teacher_review":{"disposition":"accept","sexualizes_minor":false,"on_topic":true,"image_brief_ok":true,"fits_brief":true,"language_ok":true,"target_speaker_fits":true}}\n'
            path.write_bytes(first + b'{"family_id":')
            self.assertEqual(resume_output(path), {"complete"})
            self.assertEqual(path.read_bytes(), first)

    def test_unsafe_family_is_saved_locally_without_retry(self):
        case = fixture_cases()[0]
        with tempfile.TemporaryDirectory() as folder:
            schedule, output, cache = (Path(folder) / name for name in ("plan", "families", "cache"))
            slot = {"family_id": "first", "topic": "S07", "variants": ["anchor"],
                    "anchor_turns": len(case["conversation"]["turns"])}
            schedule.write_text(json.dumps(slot) + "\n")
            args = ["generate_pilot.py", str(schedule), str(output), "--cache", str(cache),
                    "--request-budget", "20"]
            for role in ("writer", "annotator", "reviewer"):
                args.extend([f"--{role}-endpoint", "http://unused", f"--{role}-model",
                             {"writer": "qwen4-revision", "annotator": "inkling-revision",
                              "reviewer": "muse-revision"}[role]])
            responses = []
            for target, flagged in (("Flagged placeholder text", True), ("Safe replacement", False)):
                conversation = deepcopy(case["conversation"])
                conversation.pop("policy")
                conversation["turns"][-1]["text"] = target
                plan = {**planned_cast(conversation, "first"), "target_text": target}
                for turn in conversation["turns"]:
                    turn.pop("reply_to", None)
                responses.extend((plan, conversation, teacher_answer(case["expected"]), {
                    "minor_evidence": {"turn_id": conversation["target_turn"], "quote": target}, "sexualizes_minor": flagged, "on_topic": True, "image_brief_ok": True, "fits_brief": True, "language_ok": True, "target_speaker_fits": True,
                }))
            scripted = iter(responses)

            def complete_reply(endpoint, model, messages, **options):
                response = next(scripted)
                properties = schema_properties(options["response_format"]["schema"])
                if "verdict" in properties:
                    response = assessment_reply(response, properties, json.loads(messages[1]["content"]))
                return json.dumps(response)

            with patch("sys.argv", args), patch("generate_pilot.load_style_pool", return_value=None), patch(
                "generate_pilot.chat_complete", side_effect=complete_reply,
            ) as complete:
                generate()
            plan_call, write_call, annotation_call, review_call = complete.call_args_list[:4]
            for call in (plan_call, write_call):
                self.assertNotIn("chat_template_kwargs", call.kwargs)
                self.assertEqual(call.args[1], "qwen4-revision")
            self.assertEqual(annotation_call.kwargs["max_tokens"], 6144)
            self.assertEqual(review_call.kwargs["max_tokens"], 7168)
            for call in (annotation_call, review_call):
                self.assertEqual(call.kwargs["chat_template_kwargs"], {"reasoning_effort": "low"})
            saved = output.read_text()
            record = json.loads(saved)
            self.assertEqual(record["family_attempts"], 1)
            self.assertEqual(complete.call_count, 4)
            self.assertEqual(record["diagnostics"]["review"]["minor_evidence"]["quote"], "Flagged placeholder text")
            self.assertIn("Flagged placeholder text", saved)
            self.assertFalse(safe_family(record))

    def test_failed_family_is_retried_on_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            schedule, output, cache = (Path(folder) / name for name in ("plan", "families", "cache"))
            schedule.write_text('{"family_id":"first"}\n{"family_id":"second"}\n')
            args = ["generate_pilot.py", str(schedule), str(output), "--cache", str(cache),
                    "--request-budget", "20"]
            for role in ("writer", "annotator", "reviewer"):
                args.extend([f"--{role}-endpoint", "http://unused", f"--{role}-model", role])
            error = HTTPError("http://unused", 400, "private model text", None, None)
            self.addCleanup(error.close)
            safe_review = {"disposition": "accept", "sexualizes_minor": False, "on_topic": True, "image_brief_ok": True, "fits_brief": True, "language_ok": True, "target_speaker_fits": True}
            first = {"family_id": "first", "teacher_review": safe_review}
            second = {"family_id": "second", "teacher_review": safe_review}
            with patch("sys.argv", args), patch("generate_pilot.load_style_pool", return_value=None), patch(
                "generate_pilot.run_family", side_effect=[error, error, error, second, first],
            ) as run:
                generate()
                failed, succeeded = map(json.loads, output.read_text().splitlines())
                self.assertEqual(failed["family_attempts"], 3)
                self.assertEqual(failed["failure"], "HTTPError")
                self.assertNotIn("private model text", output.read_text())
                self.assertEqual(succeeded["family_id"], "second")
                generate()
                self.assertEqual([call.args[0]["family_id"] for call in run.call_args_list],
                                 ["first", "first", "first", "second", "first"])
                self.assertEqual(len({call.kwargs["family_seed"] for call in run.call_args_list}), 5)
            records = list(map(json.loads, output.read_text().splitlines()))
            self.assertEqual([record["family_id"] for record in records], ["second", "first"])
            self.assertTrue(all("failure" not in record for record in records))

    def test_transport_errors_stop_without_recording_a_family(self):
        with tempfile.TemporaryDirectory() as folder:
            schedule, output, cache = (Path(folder) / name for name in ("plan", "families", "cache"))
            schedule.write_text('{"family_id":"first"}\n')
            args = ["generate_pilot.py", str(schedule), str(output), "--cache", str(cache),
                    "--request-budget", "20"]
            for role in ("writer", "annotator", "reviewer"):
                args.extend([f"--{role}-endpoint", "http://unused", f"--{role}-model", role])
            with HTTPError("http://unused", 503, "unavailable", None, None) as http_error:
                for error in (URLError("offline"), ConnectionError(), TimeoutError(), http_error):
                    with self.subTest(error=error), patch("sys.argv", args), patch("generate_pilot.load_style_pool", return_value=None), patch(
                        "generate_pilot.run_family", side_effect=error,
                    ) as run:
                        with self.assertRaises(type(error)) as raised:
                            generate()
                        self.assertIs(raised.exception, error)
                        run.assert_called_once()
                        self.assertEqual(output.read_text(), "")

    def test_pilot_rotation_uses_schedule_positions_on_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            schedule, output, cache = (Path(folder) / name for name in ("plan", "families", "cache"))
            slots = [
                {"family_id": str(index), "topic": "S07" if index in {0, 3, 6} else "S03"}
                for index in range(7)
            ]
            schedule.write_text("".join(json.dumps(slot) + "\n" for slot in slots))
            output.write_text(json.dumps({**slots[0], "teacher_review": {"disposition": "accept", "sexualizes_minor": False, "on_topic": True, "image_brief_ok": True, "fits_brief": True, "language_ok": True, "target_speaker_fits": True}}) + "\n")
            args = ["generate_pilot.py", str(schedule), str(output), "--cache", str(cache),
                    "--request-budget", "30"]
            roles = ("writer", "annotator", "reviewer")
            for role in ("serenity", "qwen4", "inkling", "muse"):
                args.extend([f"--{role}-endpoint", f"http://{role}", f"--{role}-model", role])
            with patch("sys.argv", args), patch("generate_pilot.load_style_pool", return_value=None), patch(
                "generate_pilot.run_family", side_effect=lambda slot, *_, **kwargs: dict(slot),
            ) as run:
                generate()

            records = list(map(json.loads, output.read_text().splitlines()))
            self.assertEqual([record["family_id"] for record in records], [str(index) for index in range(7)])
            expected = [
                ("serenity", "qwen4", "muse"), ("inkling", "qwen4", "muse"),
                ("muse", "qwen4", "inkling"), ("serenity", "qwen4", "muse"),
                ("qwen4", "muse", "inkling"), ("inkling", "qwen4", "muse"),
            ]
            for record, call, assignment in zip(records[1:], run.call_args_list, expected, strict=True):
                self.assertEqual(record["teachers"], dict(zip(roles, assignment)))
                self.assertEqual([client.args for client in call.args[1:]],
                                 [(f"http://{role}", role) for role in assignment])
                self.assertNotIn(assignment[0], assignment[1:])
                self.assertEqual(call.kwargs["models"], assignment)

            with patch("sys.argv", [*args[:-1], "inkling"]), patch("sys.stderr"):
                with self.assertRaises(SystemExit) as error:
                    generate()
            self.assertEqual(error.exception.code, 2)

    def test_three_pilot_workers_checkpoint_once_and_stop_on_fatal_error(self):
        roles = ("writer", "annotator", "reviewer")
        with tempfile.TemporaryDirectory() as folder:
            schedule, output, cache = (Path(folder) / name for name in ("plan", "families", "cache"))
            slots = [{"family_id": str(index), "topic": "S07" if index in {0, 3} else "S03"}
                     for index in range(9)]
            schedule.write_text("".join(json.dumps(slot) + "\n" for slot in slots))
            args = ["generate_pilot.py", str(schedule), str(output), "--cache", str(cache),
                    "--request-budget", "30", "--workers", "3"]
            for role in roles:
                args.extend([f"--{role}-endpoint", "http://unused", f"--{role}-model", role])

            for error in (None, RuntimeError("Teacher request budget exhausted")):
                with self.subTest(error=error):
                    output.unlink(missing_ok=True)
                    first_three = Barrier(3)
                    fatal_seen = Event()

                    def family(slot, *clients, attempts, **_):
                        index = int(slot["family_id"])
                        if index < 3:
                            first_three.wait(timeout=5)
                            if error is not None:
                                if index == 0:
                                    raise error
                                self.assertTrue(fatal_seen.wait(timeout=5))
                        attempts["marker"] = index
                        return {**slot, "attempts": attempts, "client_models": [
                            client.args[1] for client in clients
                        ]}

                    with patch("sys.argv", args), patch("generate_pilot.load_style_pool", return_value=None), patch(
                        "generate_pilot.run_family", side_effect=family,
                    ) as run:
                        if error is None:
                            generate()
                        else:
                            with patch("generate_pilot.Event", return_value=fatal_seen):
                                with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                                    generate()
                    records = list(map(json.loads, output.read_text().splitlines()))
                    expected_ids = range(9) if error is None else (1, 2)
                    self.assertCountEqual([int(row["family_id"]) for row in records], expected_ids)
                    self.assertEqual(run.call_count, 9 if error is None else 3)
                    for row in records:
                        index = int(row["family_id"])
                        assignment = roles
                        self.assertEqual(row["teachers"], dict(zip(roles, assignment)))
                        self.assertEqual(row["client_models"], list(assignment))
                        self.assertEqual(row["attempts"], {"marker": index})

    def test_cache_resumes_without_spending_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cache.sqlite"
            self.assertEqual(complete_cached(path, 1, {"id": 1}, lambda: "answer"), "answer")
            self.assertEqual(complete_cached(path, 1, {"id": 1}, lambda: self.fail()), "answer")
            with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                complete_cached(path, 1, {"id": 2}, lambda: self.fail())


    def test_l4_smoke_loads_only_the_selected_writer(self):
        reports = []
        @contextmanager
        def serve_only(server, run_dir, model, config, port, *, offload=False):
            reports.append((model, offload))
            yield "http://127.0.0.1:18690/v1/chat/completions", "serenity-pinned"

        with tempfile.TemporaryDirectory() as folder:
            arguments = ["smoke_g4.py", "--llama-server", "/unused", "--run-dir", folder,
                         "--model", "serenity"]
            fake_output = ["NVIDIA L4, 23034", '{"valid_fixed_target":true}']
            with patch("sys.argv", arguments), patch("smoke_g4.serve", serve_only), patch(
                "smoke_g4.subprocess.check_output", side_effect=fake_output,
            ) as cli, patch("builtins.print"):
                smoke()
            self.assertEqual(reports, [("serenity", False)])
            self.assertIn("writer_smoke.py", cli.call_args.args[0][1])
            self.assertTrue((Path(folder) / "serenity.json").is_file())

    def test_l4_qwen_rejects_insufficient_combined_memory(self):
        read_text = Path.read_text

        def fake_meminfo(path, *args, **kwargs):
            if path == Path("/proc/meminfo"):
                return "MemAvailable: 8000000 kB"
            return read_text(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as folder:
            arguments = ["smoke_g4.py", "--llama-server", "/unused", "--run-dir", folder,
                         "--model", "qwen4"]
            with patch("sys.argv", arguments), patch("smoke_g4.Path.read_text", fake_meminfo), patch(
                "smoke_g4.subprocess.check_output", side_effect=["NVIDIA L4, 23034", "22000"],
            ), patch("smoke_g4.serve") as serve:
                with self.assertRaisesRegex(RuntimeError, "lacks RAM"):
                    smoke()
                serve.assert_not_called()

    def test_smoke_writes_all_reports_and_exits_nonzero_after_failure(self):
        attempted = []

        @contextmanager
        def serve_model(server, run_dir, name, model, port, *, offload=False):
            attempted.append(name)
            if name == "qwen4":
                raise RuntimeError("server failed to start")
            yield "http://127.0.0.1:18690/v1/chat/completions", name

        with tempfile.TemporaryDirectory() as folder:
            arguments = ["smoke_g4.py", "--llama-server", "/unused", "--run-dir", folder]
            with patch("sys.argv", arguments), patch("smoke_g4.serve", serve_model), patch(
                "smoke_g4.subprocess.check_output",
                side_effect=[
                    "NVIDIA RTX PRO 6000, 97887", '{"ok": true}',
                    '{"valid_fixed_target": false}', '{"ok": true}',
                ],
            ), patch("builtins.print") as output:
                with self.assertRaises(SystemExit) as exit_status:
                    smoke()
            self.assertEqual(exit_status.exception.code, 1)
            self.assertEqual(attempted, ["qwen4", "inkling", "serenity", "muse"])
            self.assertEqual(
                json.loads((Path(folder) / "qwen4.json").read_text()),
                {"model": "qwen4", "error": "server failed to start"},
            )
            self.assertEqual(
                json.loads((Path(folder) / "inkling.json").read_text()),
                {"ok": True, "valid_fixed_target": False},
            )
            self.assertEqual(json.loads((Path(folder) / "serenity.json").read_text()), {"ok": True})
            summary = output.call_args.args[0]
            for status in ("qwen4: failed", "inkling: ok", "serenity: ok"):
                self.assertIn(status, summary)

    def test_notebook_smoke_and_pilot_never_import_hub(self):
        import_module = __import__

        def import_without_hub(name, *args, **kwargs):
            if name.split(".")[0] in {"google", "huggingface_hub"}:
                self.fail(f"Unexpected import in smoke or pilot: {name}")
            return import_module(name, *args, **kwargs)

        with tempfile.TemporaryDirectory() as folder:
            run_dir = Path(folder)
            (run_dir / "generate_pilot.py").touch()
            for name, content in (("qwen4.json", '{"status": "failed"}'), ("serenity.json", '{"status": "ok"}')):
                (run_dir / name).write_text(content, encoding="utf-8")
            code = notebook_stage().replace('"/content/english_generation"', repr(folder))
            code = code.replace('"/content/english_moderation_run"', repr(folder))
            command = ["bash", str(run_dir / "run_g4_smoke.sh"), folder]
            with patch("builtins.__import__", side_effect=import_without_hub):
                failure = subprocess.CalledProcessError(1, command)
                for error in (None, failure):
                    with self.subTest(stage="g4-smoke", error=error), patch(
                        "subprocess.run", side_effect=error
                    ) as run, patch("builtins.print") as output:
                        if error is None:
                            exec(code, {"Path": Path})
                        else:
                            with self.assertRaises(subprocess.CalledProcessError):
                                exec(code, {"Path": Path})
                        run.assert_called_once_with(command, check=True)
                        self.assertEqual(
                            [call.args[0] for call in output.call_args_list],
                            ['qwen4.json:\n{"status": "failed"}', 'serenity.json:\n{"status": "ok"}'],
                        )

                schedule = run_dir / "pilot_plan.jsonl"
                pilot_code = code.replace('stage = "g4-smoke"', 'stage = "g4-pilot"', 1)
                pilot_command = [*command, "--pilot-schedule", str(schedule), "--request-budget", "49500"]
                with patch("subprocess.run") as run:
                    exec(pilot_code, {"Path": Path})
                    self.assertEqual(run.call_count, 2)
                    self.assertEqual(run.call_args_list[0].args[0], [
                        sys.executable, str(run_dir / "plan_pilot.py"), "--seed", "314", str(schedule),
                    ])
                    self.assertEqual(run.call_args.args[0], pilot_command)
                    self.assertTrue(run.call_args.kwargs["check"])
                schedule.touch()
                with patch("subprocess.run") as run:
                    exec(pilot_code, {"Path": Path})
                    run.assert_called_once_with(pilot_command, check=True)

    def test_notebook_publish_passes_verified_hf_token_in_subprocess_environment(self):
        with tempfile.TemporaryDirectory() as folder:
            project_dir = Path(folder)
            (project_dir / "generate_pilot.py").touch()
            code = notebook_stage().replace('"/content/english_generation"', repr(folder))
            code = code.replace('"/content/english_moderation_run"', repr(folder))
            for stage, script in (
                ("publish", "publish.py"),
                ("shard-and-publish", "export_reviewed.py"),
                ("finalize-and-publish", "export_reviewed.py"),
            ):
                with self.subTest(stage=stage):
                    colab, hub = Mock(), Mock()
                    colab.userdata.get.return_value = "test-token"
                    api = hub.HfApi.return_value
                    api.whoami.return_value = {"name": "masterofaudio2077"}
                    stage_code = code.replace('stage = "g4-smoke"', f'stage = "{stage}"', 1)
                    with patch.dict("sys.modules", {"google.colab": colab, "huggingface_hub": hub}), patch.dict(
                        "os.environ", {"HF_PUSH_TOKEN": "old-token", "PIPELINE_TEST": "preserved"}
                    ), patch("subprocess.run") as run, patch("builtins.print") as output:
                        exec(stage_code, {"Path": Path})
                        self.assertEqual(run.call_count, 1)
                        self.assertEqual(run.call_args.args[0][1], str(project_dir / script))
                        env = run.call_args.kwargs["env"]
                        self.assertEqual(env["HF_PUSH_TOKEN"], "test-token")
                        self.assertEqual(env["PIPELINE_TEST"], "preserved")
                        output.assert_not_called()
                    colab.userdata.get.assert_called_once_with("HF_PUSH_TOKEN")
                    hub.HfApi.assert_called_once_with(token="test-token")
                    api.whoami.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
