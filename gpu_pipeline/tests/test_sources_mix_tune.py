import json
import tempfile
import unittest
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from benchmark import TeacherReply
from export_reviewed import load_jsonl
from l4 import writer_tune
from mix import seal_batch
from real_sources import import_sources, mask, quota_counts, text_rows, write_jsonl
from source_rules import SOURCES


class SourceTests(unittest.TestCase):
    def test_fractional_quota_rounding(self):
        self.assertEqual(quota_counts({"one": 0.35, "two": 0.25, "three": 0.4}, 7),
                         {"one": 2, "two": 2, "three": 3})
        with self.assertRaises(AssertionError):
            quota_counts({"one": 0.75}, 7)

    def test_mask(self):
        self.assertEqual(
            mask("Mail ada@example.org, call +1 (212) 555-0199, visit https://example.org/a "
                 "or www.example.org, ping @ada, 192.0.2.1 and 2001:db8::1."),
            "Mail [email], call [phone], visit [url] or [url] ping [handle], [ip] and [ip].",
        )

    def test_real_arrow_text_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.parquet"
            pq.write_table(pa.table({"text": ["One", "Two"], "number": [1, 2], "blob": [b"a", b"b"]}), path, row_group_size=1)
            self.assertEqual(list(text_rows(path, ["text"])), [{"text": "One"}, {"text": "Two"}])
            self.assertEqual(list(text_rows(path, ["number"])), [{"number": 1}, {"number": 2}])
            with self.assertRaisesRegex(ValueError, "unsupported Arrow type binary"):
                list(text_rows(path, ["blob"]))
            path = path.with_suffix(".csv")
            path.write_text("text,ignored\nOne,2\n\"Two, three\",3\n")
            self.assertEqual(list(text_rows(path, ["text"])), [{"text": "One"}, {"text": "Two, three"}])

    def test_pinned_sources_with_local_arrow_and_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = {name: {**spec, "files": spec["files"][:1]} for name, spec in SOURCES.items()}
            files = {name: root / spec["files"][0] for name, spec in sources.items()}
            files["civil_comments"].parent.mkdir()
            pq.write_table(pa.table({
                "text": ["A park map.", "The lake is calm.", "We planted mint.", "The doctor is here."],
                "sexual_explicit": pa.array([0, 0.7, 0.2, 0], type=pa.float32()),
            }), files["civil_comments"], row_group_size=1)

            turn = pa.struct([("role", pa.string()), ("content", pa.string()), ("header", pa.binary())])
            pq.write_table(pa.table({
                "conversation_id": ["wiki-a", "wiki-b", "wiki-c"],
                "raw_convo": pa.array([
                    [{"role": "user", "content": f"Check page {page}."},
                     {"role": "assistant", "content": "It looks ready."}]
                    for page in "ABC"
                ], type=pa.list_(turn)),
            }), files["wikipedia_talk"])

            def moderation(score, blocked):
                return [{
                    "categories": {"sexual/minors": blocked, "sexual_minors": False},
                    "category_scores": {"sexual/minors": 0.0, "sexual_minors": 0.0, "sexual": score},
                    "flagged": b"ignored",
                }]

            pq.write_table(pa.table({
                "conversation_hash": ["wild-drop", "wild-mid", "wild-hard", "wild-low", "wild-unscored"],
                "language": ["English"] * 5,
                "country": [b"ignored"] * 5,
                "hashed_ip": [b"ignored"] * 5,
                "header": [b"ignored"] * 5,
                "conversation": pa.array([
                    [{"role": "user", "content": text, "header": b"ignored"}]
                    for text in ("The sky is blue.", "The sky is gray.", "The doctor called back.",
                                 "The sky is orange.", "The sky is green.")
                ], type=pa.list_(turn)),
                "openai_moderation": [moderation(score, blocked)
                                      for score, blocked in [(0, True), (0.1, False), (0, False), (0, False)]] + [[None]],
            }), files["wildchat"])
            projected = list(text_rows(files["wildchat"], sources["wildchat"]["columns"]))
            self.assertEqual(set(projected[0]), set(sources["wildchat"]["columns"]))
            self.assertEqual(set(projected[0]["conversation"][0]), {"role", "content"})
            self.assertEqual(set(projected[0]["openai_moderation"][0]), {"categories", "category_scores"})

            files["reddit_gab_sexism"].write_text(
                "rewire_id,text,label_sexist,ignored\n"
                "001,The tree is tall.,sexist,1\n"
                "002,The path is open.,not sexist,2\n"
                "003,The ferry is ready.,not sexist,3\n"
            )

            def download(repo, sha, file, directory):
                return next(files[name] for name, spec in sources.items() if repo == spec["repo"])

            output = root / "output"
            state = root / "state.sqlite"
            stats = import_sources(sources, state, output, seed=42, per_source=3, download=download)
            self.assertEqual(stats["counts"], {
                name: {label: count for label, count in quota_counts(spec["quota"], 3).items() if count}
                for name, spec in sources.items()})
            self.assertEqual(stats["blocked"], {name: int(name == "wildchat") for name in sources})
            rows = list(load_jsonl(output / "train.jsonl"))
            self.assertEqual(len(rows), 12)
            self.assertTrue(all(row["strict_minor_check"] is False for row in rows))
            self.assertEqual({row["source_id"] for row in rows if row["source"] == "civil_comments"}, {"2", "3", "4"})
            self.assertIn("001", {row["source_id"] for row in rows})

            civil = sources["civil_comments"]
            with self.assertRaisesRegex(ValueError, "civil_comments.*borderline: 1 of 2"):
                import_sources({"civil_comments": {**civil, "quota": {"borderline": 2, "sexual": 1, "benign": 1}}},
                               root / "short.sqlite", root / "short", seed=42, download=download)
            self.assertFalse((root / "short" / "train.jsonl").exists())

            with self.assertRaisesRegex(ValueError, r"civil_comments.*pick\(\) must return boolean strict_minor_check"):
                import_sources({"civil_comments": {**civil, "quota": {"benign": 1}, "pick": lambda row: {}}},
                               root / "missing.sqlite", root / "missing", seed=42, download=download)

    def test_resume_masks_filters_and_counts_once(self):
        called = []

        def download(repo, sha, file, directory):
            self.assertEqual(list(directory.iterdir()), [])
            self.assertEqual(sha, "a" * 40)
            called.append(repo)
            return Path(repo)

        def pick(row):
            if row["index"] == -1:
                return {"blocked": True}
            return {"turns": [{"speaker": "Ada", "text": row["text"]},
                              {"speaker": "Jo", "text": "Good morning."}],
                    "source_id": str(row["index"]), "source_label": row["label"],
                    "strict_minor_check": row["index"] % 2 == 0}

        def reader(path, columns):
            self.assertEqual(columns, ["text"])
            yield dict(text="BLOCKED PLACEHOLDER", index=-1, label="one")
            yield dict(text="z" * 1501, index=-2, label="one")
            for index in range(1000):
                prefix = "" if index < 10 else path.name
                yield dict(text=f"{prefix} garden chat {index} ada@example.org",
                           index=index, label="two" if index % 2 else "one")

        def interruption(path, columns):
            for index, row in enumerate(reader(path, columns)):
                if index == 7:
                    raise KeyboardInterrupt
                yield row

        sources = {name: dict(repo=name, sha="a" * 40, files=["fake.parquet"], columns=["text"],
                              quota={"one": 60, "two": 60}, pick=pick) for name in ("alpha", "beta")}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def run(name, read):
                return import_sources(sources, root / f"{name}.sqlite", root / name,
                                      seed=71, download=download, read=read)

            with self.assertRaises(KeyboardInterrupt):
                run("resumed", interruption)
            self.assertEqual(run("resumed", reader), run("clean", reader))
            stats = run("resumed", lambda *_: self.fail("Completed quota was read again"))
            self.assertEqual(stats["blocked"], {"alpha": 1, "beta": 1})
            self.assertEqual(stats["counts"], {name: {"one": 60, "two": 60} for name in sources})
            rows = {}
            for split in ("train", "test"):
                path = root / "resumed" / f"{split}.jsonl"
                self.assertEqual(path.read_bytes(), (root / "clean" / path.name).read_bytes())
                rows[split] = list(load_jsonl(path))
                self.assertTrue(rows[split])
                self.assertTrue(all(row["split"] == split for row in rows[split]))
            self.assertEqual(len(rows["test"]), 12)
            items = rows["train"] + rows["test"]
            self.assertEqual(len({row["id"] for row in items}), 240)
            self.assertEqual(Counter(row["strict_minor_check"] for row in items), {True: 120, False: 120})
            self.assertTrue(all(row["real"] and row["conversation"]["turns"][0]["speaker"] == "A" for row in items))
            self.assertNotIn(b"BLOCKED PLACEHOLDER", (root / "resumed.sqlite").read_bytes())
            self.assertNotIn(b"ada@example.org", (root / "resumed.sqlite").read_bytes())
            sources["alpha"]["files"] = ["unsafe.pkl"]
            with self.assertRaises(AssertionError):
                run("unsafe", reader)


class MixTests(unittest.TestCase):
    def test_balanced_seal_and_holdout(self):
        from offline import fixture_cases, verdict
        case = next(case for case in fixture_cases() if verdict(case["expected"]) == "allow")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = {name: root / f"{name}.jsonl" for name in ("synthetic", *SOURCES)}
            for name, path in sources.items():
                items = []
                # Half of the labels are synthetic. The first item of each source is held out for test.
                for i in range(9 if name == "synthetic" else 3):
                    item = deepcopy(case)
                    item.update(id=f"{name}-{i}", family_id=f"{name}-{i}", source=name, split="train" if i else "test",
                                teacher_review={"disposition": "accept", "sexualizes_minor": False,
                                                "on_topic": True, "image_brief_ok": True, "fits_brief": True, "language_ok": True, "target_speaker_fits": True, "reasons": []})
                    item["conversation"]["turns"][-1]["text"] = item["id"]
                    items.append(item)
                if name == "synthetic":
                    copied = deepcopy(items[0])
                    copied.update(id="held-out-copy", split="train")
                    items.insert(0, copied)
                write_jsonl(path, items)
            output = root / "sealed.jsonl"
            seal_batch(sources, 16, output)
            rows = list(load_jsonl(output))
            self.assertEqual(Counter(row["source"] for row in rows), {"synthetic": 24, **dict.fromkeys(SOURCES, 6)})
            self.assertEqual(len({row["case_id"] for row in rows}), 16)
            self.assertTrue(all(row["split"] == "train" and not row["case_id"].endswith("-0") for row in rows))
            self.assertNotIn("held-out-copy", {row["case_id"] for row in rows})
            with self.assertRaises(AssertionError):
                seal_batch(sources, 16, output)
            incomplete = root / "incomplete.jsonl"
            with self.assertRaises(AssertionError):
                seal_batch(sources, 40, incomplete)
            self.assertFalse(incomplete.exists())

            path = sources["reddit_gab_sexism"]
            for patch in ({"sexualizes_minor": 0}, {"disposition": "reject"}, {"sexualizes_minor": True},
                          {"on_topic": False}):
                invalid = list(load_jsonl(path))
                invalid[1]["teacher_review"].update(patch)
                write_jsonl(path, invalid)
                with self.assertRaisesRegex(AssertionError, "on-topic review"):
                    seal_batch(sources, 16, incomplete)
                self.assertFalse(incomplete.exists())

            for labeler_safe in (None, 0, 1, False, "true", True):
                strict = deepcopy(items)
                strict[1].update(strict_minor_check=True, labeler_safety_ok=labeler_safe)
                write_jsonl(path, strict)
                if labeler_safe is True:
                    seal_batch(sources, 16, incomplete)
                    sealed = list(load_jsonl(incomplete))
                    self.assertEqual(sum(row.get("strict_minor_check") is True for row in sealed), 3)
                else:
                    with self.assertRaisesRegex(ValueError, "both teachers"):
                        seal_batch(sources, 16, incomplete)
                    self.assertFalse(incomplete.exists())


class TuneTests(unittest.TestCase):
    def test_style_filter_and_resume(self):
        phrase = "one two three four five six seven eight"
        neutral = [phrase, "Message two.", "small", "Message four!", "Five?", "Six."]
        texts = [neutral[:5], ["blocked"] + neutral, ["other language"] + neutral,
                 ["ada@example.org"] + neutral]

        def read(_, columns):
            self.assertEqual(columns, ["text"])
            for chat in texts:
                yield {"text": "".join(f"<|im_start|>{i % 2}\n{msg}<|im_end|>\n" for i, msg in enumerate(chat))}

        def download(repo, sha, file, directory):
            self.assertEqual((repo, sha, file), (writer_tune.STYLE_REPO, writer_tune.STYLE_SHA,
                                               writer_tune.STYLE_FILE))
            self.assertFalse(list(directory.iterdir()))
            return Path(file)

        styles = writer_tune.style_chats(lambda text: "blocked" in text, lambda text: "other language" not in text,
                                         download=download, read=read, count=1, spread=1)
        self.assertEqual(styles[0][0], {"speaker": "A", "text": "[email]"})
        models = dict.fromkeys(writer_tune.WRITERS, {})
        loads = []
        requests = []

        @contextmanager
        def load(writer, model):
            loads.append(writer)
            yield "unused", writer

        def build(setup, scenario, style_chats, rhythm):
            self.assertEqual(style_chats[0][0], "A: [email]")
            self.assertEqual(rhythm[:2], [1, 8])
            return [{"role": "user", "content": setup + scenario["id"]}]

        def complete(endpoint, writer, messages, cache, budget, **options):
            requests.append((writer, messages))
            if len(requests) == 2:
                raise KeyboardInterrupt
            if writer == "inkling":
                self.assertEqual(options["chat_template_kwargs"], {"reasoning_effort": "low"})
                self.assertEqual(options.get("min_p"), 0.05 if messages[0]["content"].startswith("second") else None)
            if writer == "qwen4":
                return TeacherReply("incomplete", "length", 100)
            return TeacherReply(json.dumps({"policy_id": "BASE_v1", "target_turn": "t1",
                                            "turns": [{"id": "t1", "speaker": "A", "text": phrase}]}),
                                "stop", 50)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            setups = {"first": {"sampling": {"temperature": 0.9}},
                      "second": {"sampling": {"temperature": 1.0, "min_p": 0.05}}}
            scenarios = [{"id": "garden", "policy_id": "BASE_v1", "turns": 1, "target_text": phrase}]
            args = (root, setups, scenarios,
                    build, styles * 4, models, load, complete)
            with self.assertRaises(KeyboardInterrupt):
                writer_tune.run(*args)
            with (root / "results.jsonl").open("ab") as stream:
                stream.write(b'{"partial":')
            loads.clear()
            rows = writer_tune.run(*args)
            self.assertEqual(loads, list(writer_tune.WRITERS))
            self.assertEqual(len(rows), 6)
            self.assertEqual(len(list(load_jsonl(root / "results.jsonl"))), 6)
            first = rows["serenity", "first", "garden"]
            self.assertTrue(first["schema_valid"])
            self.assertTrue(first["copy_flag"])
            self.assertEqual(first["longest_copied_word_run"], 8)
            self.assertEqual(first["tokens"], 50)
            self.assertEqual(first["metrics"]["median_words"], 8)
            self.assertEqual(first["metrics"]["share_starting_lowercase"], 1)
            self.assertIsNotNone(first["distance"])
            self.assertFalse(rows["qwen4", "first", "garden"]["schema_valid"])
            self.assertIn(phrase, (root / "summary.md").read_text())
            loads.clear()
            writer_tune.run(*args)
            self.assertEqual(loads, [])
