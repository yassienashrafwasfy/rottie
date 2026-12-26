"""The real chat stream, on invented messages."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from annotate_imported import annotate_imported
from export_reviewed import load_jsonl
from mix import quotas, seal_batch
from normalize_real import MAX_TURNS, chat_cases
from offline import fixture_cases, schema_properties, verdict
from real_sources import clean_turns, write_jsonl
from teacher_fixtures import teacher_answer

PEOPLE = ["bramble", "Quill_7", "otto", "vexa", "nimbus"]


def stream(channel, count, *, start=0, pause_at=()):
    time = 1_000_000
    for number in range(start, start + count):
        time += 7200 if number - start in pause_at else 20
        yield {"channel": channel, "author": PEOPLE[number % 5], "text": f"note {channel} {number} about the garden", "time": time}


class ChatStreamTest(unittest.TestCase):
    def test_windows_keep_every_speaker_and_hide_names(self):
        rows = list(stream("a", 60))
        rows[0]["text"] = "Quill_7 and @otto see https://example.org/x <@123456> <:wave:99>"
        rows[1]["text"] = ""
        rows[2].update(text="", attachment=True)
        rows.append({"channel": "a", "author": "beep", "text": "bot line", "bot": True})
        cases, counts = chat_cases(rows, seed=1)
        self.assertEqual(counts["kept"], len(cases))
        self.assertGreater(max(len({t["speaker"] for t in c["conversation"]["turns"]}) for c in cases), 3)
        text = json.dumps([c["conversation"]["turns"] for c in cases])
        for hidden in (*PEOPLE, "example.org", "123456", "bot line"):
            self.assertNotRegex(text, rf"(?i)\b{hidden}\b")
        self.assertIn("[url] [handle] :wave:", text)
        self.assertIn("[attachment]", text)
        for case in cases:
            self.assertNotIn("expected", case)
            self.assertLessEqual(len(case["conversation"]["turns"]), MAX_TURNS)
            self.assertEqual(case["conversation"]["target_turn"], case["conversation"]["turns"][-1]["id"])
            self.assertEqual((case["source"], case["real"]), ("real_chat", True))
        # A name used inside a message is the same drawn name as on that person's own lines.
        first = next(c for c in cases if "[url]" in json.dumps(c))["conversation"]["turns"]
        self.assertIn(first[0]["text"].split()[0], {t["speaker"] for t in first})
        self.assertEqual(cases, chat_cases(rows, seed=1)[0])

    def test_pauses_screen_and_reserved_chats(self):
        rows = list(stream("a", 14, pause_at=(7,)))
        cases, _ = chat_cases(rows, seed=2)
        self.assertEqual(sorted(len(c["conversation"]["turns"]) for c in cases), [7, 7])
        reserved = [[{"speaker": "A", "text": rows[2]["text"]}, {"speaker": "B", "text": rows[3]["text"]}]]
        kept, counts = chat_cases(rows, seed=2, reserved=reserved)
        self.assertEqual((len(kept), counts["reserved"]), (1, 1))
        rows[9]["text"] = "my daughter said the nudes thing at school"
        kept, counts = chat_cases(rows, seed=2)
        self.assertEqual((len(kept), counts["screened"]), (1, 1))
        alone = [{**row, "author": "otto"} for row in stream("b", 8)]
        self.assertEqual(chat_cases(alone, seed=2)[0], [])

    def test_other_sources_still_take_three_speakers(self):
        turns = [{"speaker": name, "text": "hi"} for name in "wxyz"]
        self.assertIsNone(clean_turns(turns))
        self.assertEqual(len(clean_turns(turns, "ABCD")), 4)

    def test_proposed_mix_seals_labeled_chat_and_exports(self):
        shares = json.loads((Path(__file__).parents[1] / "configs/mix.real_chat.json").read_text())["shares"]
        self.assertAlmostEqual(sum(shares.values()), 1)
        self.assertEqual(max(shares, key=lambda name: shares[name] if name != "synthetic" else 0), "real_chat")
        allow = next(case for case in fixture_cases() if verdict(case["expected"]) == "allow")
        review = {"disposition": "accept", "sexualizes_minor": False, "on_topic": True, "image_brief_ok": True,
                  "fits_brief": True, "language_ok": True, "target_speaker_fits": True, "reasons": []}
        chats, _ = chat_cases([row for name in "abcdefgh" for row in stream(name, 30)], seed=3)
        answer = teacher_answer({**allow["expected"], "evidence_turns": []})

        def annotate(messages, schema):
            extra = {"relevant_policy": None} if "relevant_policy" in schema_properties(schema) else {}
            return json.dumps({**answer, **extra})

        # Stands in for the labeler. No chat here has a reversible rule, which must not stop the run.
        labeled = list(annotate_imported([c for c in chats if c["split"] == "train"][:7], annotate,
                                         lambda messages, schema: json.dumps(review), assessment_version=2))
        self.assertEqual(len(labeled), 7)
        with tempfile.TemporaryDirectory() as directory:
            sources = {name: Path(directory) / f"{name}.jsonl" for name in shares}
            for name, path in sources.items():
                items = []
                for number in range(quotas(20, shares)[name]):
                    item = deepcopy(allow)
                    item.update(id=f"{name}-{number}", family_id=f"{name}-{number}", source=name, split="train",
                                teacher_review=review)
                    item["conversation"]["turns"][-1]["text"] = item["id"]
                    items.append(labeled[number] if name == "real_chat" else item)
                write_jsonl(path, items)
            output = Path(directory) / "sealed.jsonl"
            seal_batch(sources, 20, output, shares)
            rows = list(load_jsonl(output))
        self.assertEqual(len({row["case_id"] for row in rows if row["source"] != "real_chat"}), 13)
        self.assertEqual(len({row["case_id"] for row in rows if row["source"] == "real_chat"}), 7)


if __name__ == "__main__":
    unittest.main()
