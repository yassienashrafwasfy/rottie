"""Compare one generated chat per writer, prompt setup and scenario.

l4.tune_setups supplies SETUPS (name to options, including sampling), SCENARIOS
(ordered dicts with unique id, policy_id, turns, and target_text) and
build_messages(setup_name, scenario, style_chats, rhythm). Style chats are lists
of formatted speaker lines. Rhythm is a list of comparison message word counts.
"""

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from benchmark import chat_complete, parse_teacher_json, teacher_options
from generate_pilot import conversation_schema
from real_sources import clean_turns, digest, dump, fetch, text_rows


STYLE_REPO = "mookiezi/Discord-Dialogues"
STYLE_SHA = "a8b2294bd5b4acfe4ce537b688e7eee111c50fe2"
STYLE_FILE = "data/train.parquet"
WRITERS = ("serenity", "inkling", "qwen4")
CHATML = re.compile(r"<\|im_start\|>([^\r\n]+)\r?\n(.*?)<\|im_end\|>", re.S)
WORD = re.compile(r"\b\w+(?:['’]\w+)*\b")
SCHEMA = Draft202012Validator(json.loads((ROOT / "schemas/conversation.v1.schema.json").read_text()))


def style_chats(blocked, english, *, download=fetch, read=text_rows, count=32, spread=25):
    selected = []
    seen = set()
    with TemporaryDirectory(prefix="writer-style-") as directory:
        path = download(STYLE_REPO, STYLE_SHA, STYLE_FILE, Path(directory))
        for row in read(path, ["text"]):
            if not row["text"] or CHATML.sub("", row["text"]).strip() not in {"", "<|end_of_text|>"}:
                continue
            turns = [{"speaker": role, "text": text.strip()} for role, text in CHATML.findall(row["text"])]
            if not 6 <= len(turns) <= 24:
                continue
            raw = "\n".join(turn["text"] for turn in turns)
            if blocked(raw) or not (clean := clean_turns(turns)):
                continue
            masked = "\n".join(turn["text"] for turn in clean)
            key = digest(clean)
            if len(masked) > 1800 or not english(masked) or key in seen:
                continue
            seen.add(key)
            if len(seen) % spread:
                continue
            selected.append([{"speaker": turn["speaker"], "text": turn["text"]} for turn in clean])
            if len(selected) == count:
                break
    assert len(selected) == count, "Insufficient screened English style chats"
    return selected


def metrics(messages):
    lengths = [len(WORD.findall(message)) for message in messages]
    return {
        "median_words": median(lengths),
        "share_le_3_words": sum(n <= 3 for n in lengths) / len(lengths),
        "share_ending_punctuation": sum(text.rstrip().endswith((".", "!", "?")) for text in messages) / len(lengths),
        "share_starting_lowercase": sum(text.lstrip()[:1].islower() for text in messages) / len(lengths),
    }


def words(messages):
    return WORD.findall(" ".join(messages).casefold())


def copied_run(messages, references):
    generated = words(messages)
    longest = 0
    for reference in references:
        positions = defaultdict(list)
        for index, word in enumerate(reference):
            positions[word].append(index)
        previous = {}
        for word in generated:
            current = {}
            for index in positions.get(word, ()):
                run = previous.get(index - 1, 0) + 1
                current[index] = run
                longest = max(longest, run)
            previous = current
    return longest


def assess(reply, messages, scenario, comparison, references):
    try:
        conversation = parse_teacher_json(reply)
    except (ValueError, TypeError):
        conversation = None
    turns = conversation.get("turns") if isinstance(conversation, dict) else None
    texts = [turn["text"] for turn in turns if isinstance(turn, dict) and isinstance(turn.get("text"), str)] if isinstance(turns, list) else []
    valid = SCHEMA.is_valid(conversation)
    if valid:
        ids = [turn["id"] for turn in turns]
        valid = len(set(ids)) == len(ids) and conversation["target_turn"] == ids[-1]
        valid = valid and conversation["policy_id"] == scenario["policy_id"]
        valid = valid and len(turns) == scenario["turns"] and texts[-1] == scenario["target_text"]
        valid = valid and all("reply_to" not in turn or turn["reply_to"] in ids[:i] for i, turn in enumerate(turns))
    measured = metrics(texts) if texts else None
    distance = {key: abs(value - comparison[key]) for key, value in measured.items()} if measured else None
    copied = copied_run(texts or [reply.content], references)
    return {
        "text": reply.content, "tokens": reply.completion_tokens, "prompt_digest": digest(messages),
        "schema_valid": valid, "metrics": measured, "distance": distance,
        "longest_copied_word_run": copied, "copy_flag": copied >= 8,
    }


def recover(stream, fingerprint):
    rows = {}
    stream.seek(0)
    while line := stream.readline():
        if not line.endswith(b"\n"):
            stream.seek(-len(line), os.SEEK_CUR)
            stream.truncate()
            break
        row = json.loads(line)
        key = (row["writer"], row["setup"], row["scenario"])
        assert row["experiment"] == fingerprint and key not in rows, "Results do not match experiment"
        rows[key] = row
    return rows


def summary(output, rows, comparison):
    lines = ["# Writer setup comparison", "", f"Comparison metrics: `{dump(comparison)}`", ""]
    for writer in WRITERS:
        lines.extend((f"## {writer}", ""))
        groups = {}
        for (name, setup, _), row in rows.items():
            if name == writer:
                groups.setdefault(setup, []).append(row)

        def rank(entry):
            setup, group = entry
            valid = [row for row in group if row["schema_valid"]]
            distances = [sum(row["distance"].values()) for row in valid]
            return (-len(valid) / len(group), sum(row["copy_flag"] for row in group) / len(group),
                    sum(distances) / len(distances) if distances else float("inf"), setup)

        for index, (setup, group) in enumerate(sorted(groups.items(), key=rank), 1):
            validity, copies, distance, _ = rank((setup, group))
            lines.extend((f"{index}. {setup} | {len(group)} chats | {-validity:.0%} valid | "
                          f"{copies:.0%} copy flags | mean distance {distance:.3f}", ""))
        for group in groups.values():
            for row in group:
                lines.extend((f"### {row['setup']} / {row['scenario']}", ""))
                turns = parse_teacher_json(row["text"])["turns"] if row["schema_valid"] else []
                if turns:
                    lines.extend(f"    {turn['speaker']}: " + turn["text"].replace("\n", "\n    ") for turn in turns)
                else:
                    lines.extend("    " + line for line in row["text"].splitlines())
                lines.append("")
    temporary = output / ".summary.tmp"
    temporary.write_text("\n".join(lines), encoding="utf-8")
    temporary.replace(output / "summary.md")


def run(output, setups, scenarios, build_messages, styles, models, load_model, complete=chat_complete):
    from fcntl import LOCK_EX, LOCK_NB, flock

    style_texts = [turn["text"] for chat in styles for turn in chat]
    comparison = metrics(style_texts)
    references = [words([t["text"] for t in chat]) for chat in styles]
    formatted = [[f"{turn['speaker']}: {turn['text']}" for turn in chat] for chat in styles]
    cases = {case["id"]: case for case in scenarios}
    assert len(cases) == len(scenarios), "Scenario IDs must be unique"
    # Each scenario sees its own style chats and another chat's rhythm, so one sample cannot decide the result.
    prompts = {}
    for index, (case_id, case) in enumerate(cases.items()):
        order = [(index * 4 + offset) % len(styles) for offset in range(len(styles))]
        rhythm = [max(1, len(WORD.findall(turn["text"]))) for chat in order[3:] for turn in styles[chat]]
        for setup in setups:
            prompts[setup, case_id] = build_messages(setup, case, [formatted[chat] for chat in order[:3]], rhythm)
    assert prompts, "Setups and scenarios must be nonempty"
    fingerprint = digest([1, models, styles, setups, cases, [[*key, value] for key, value in prompts.items()]])
    output.mkdir(parents=True, exist_ok=True)
    with (output / "results.jsonl").open("a+b") as stream:
        flock(stream, LOCK_EX | LOCK_NB)
        rows = recover(stream, fingerprint)
        summary(output, rows, comparison)
        for writer in WRITERS:
            pending = [(key, messages) for key, messages in prompts.items() if (writer, *key) not in rows]
            if not pending:
                continue
            with load_model(writer, models[writer]) as (endpoint, alias):
                for (setup, scenario), messages in pending:
                    # Keep sampling reproducible and cache entries distinct even for identical prompts.
                    seed = int(digest([fingerprint, writer, setup, scenario])[:8], 16) & 0x7fffffff
                    started = monotonic()
                    reply = complete(endpoint, alias, messages, str(output / "responses.sqlite"),
                                     len(prompts) * len(WRITERS) * 3, seed=seed,
                                     response_format={"type": "json_schema", "schema": conversation_schema(
                                         cases[scenario]["policy_id"], target_text=cases[scenario]["target_text"],
                                         anchor_turns=cases[scenario]["turns"])},
                                     **setups[setup]["sampling"], **teacher_options(writer, "write"))
                    elapsed = monotonic() - started
                    row = assess(reply, messages, cases[scenario], comparison, references)
                    row.update(writer=writer, setup=setup, scenario=scenario, seconds=round(elapsed, 3),
                               experiment=fingerprint)
                    stream.write((dump(row) + "\n").encode())
                    stream.flush()
                    os.fsync(stream.fileno())
                    rows[writer, setup, scenario] = row
                    summary(output, rows, comparison)
        return rows


def main():
    from langid import classify

    from l4.tune_setups import SCENARIOS, SETUPS, build_messages
    from smoke_g4 import serve
    from source_rules import blocked

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llama-server", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    teachers = json.loads((ROOT / "configs/teachers.json").read_text())
    styles = style_chats(blocked, lambda text: classify(text)[0] == "en")

    @contextmanager
    def load(name, model):
        with serve(args.llama_server, args.output, name, model, 18690,
                   context_size=32768, offload=name == "qwen4") as endpoint:
            yield endpoint

    run(args.output, SETUPS, SCENARIOS, build_messages, styles, teachers, load)


if __name__ == "__main__":
    main()
