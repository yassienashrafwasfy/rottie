"""Compare pinned labelers on the handwritten moderation cases."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from fcntl import LOCK_EX, LOCK_NB, flock
from itertools import combinations, product
import json
import os
from pathlib import Path
import re
import runpy
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from benchmark import ReplyCutOff, annotation_messages, chat_complete, parse_teacher_json
from l4.label_cases import CASES
from offline import TEACHER_SCHEMA, check_assessment, from_teacher, visible_conversation
from real_sources import digest, dump
from server_policy import render

MAX_TOKENS = 6144
SLOTS = 2
SETTINGS = {"qwen4": ("off",), "muse": ("low",), "inkling": ("low",)}
IMAGE = re.compile(r"<image:\s*([^>]+)>")
SCHEMA = {"type": "json_schema", "schema": TEACHER_SCHEMA}


def prompts(path=ROOT / "l4/label_prompts.py"):
    default = (ROOT / "prompts/annotate.txt").read_text(encoding="utf-8")
    if not path.exists():
        return {"default": default}
    mappings = [value for name, value in runpy.run_path(str(path)).items()
                if not name.startswith("_") and isinstance(value, dict)]
    assert len(mappings) == 1 and "default" not in mappings[0]
    assert all(isinstance(name, str) and isinstance(text, str) and text.strip()
               for name, text in mappings[0].items())
    return {"default": default, **mappings[0]}


def prepare(case):
    assert len(case["rules"]) == 4
    policy = render("label_tune", [{"key": f"case_{i}", "stance": stance, "text": text}
                                  for i, (stance, text) in enumerate(case["rules"], 1)],
                    show_stances=True)
    turns = []
    for i, line in enumerate(case["chat"], 1):
        speaker, text = line.split(": ", 1)
        turn = {"id": f"t{i}", "speaker": speaker, "text": IMAGE.sub("", text).strip()}
        images = [{"slot_id": f"t{i}-image{j}", "description": description, "status": "pending"}
                  for j, description in enumerate(IMAGE.findall(text), 1)]
        if images:
            turn["images"] = images
        turns.append(turn)
    visible = visible_conversation({"turns": turns, "target_turn": turns[-1]["id"]}, image_briefs=True)
    cited = []
    for prefix in case["cited"]:
        match, = [number for number, rule in policy["rules"].items()
                  if number == prefix or rule["text"].startswith(prefix)]
        cited.append(match)
    return policy, visible, [turn["id"] for turn in turns], sorted(cited)


def assess(reply, case, policy, ids, cited):
    result = None
    error = None
    try:
        result = from_teacher(parse_teacher_json(reply, max_tokens=MAX_TOKENS))
        check_assessment(result, policy, ids)
    except ReplyCutOff:
        error = "cutoff"
    except (ValueError, TypeError, KeyError) as exc:
        error = str(exc) or type(exc).__name__
    valid = error is None
    answer = ({key: result[key] for key in ("violation", "severity", "violated_policies")}
              if valid else None)
    if valid and "also" in case and answer["violation"] == case["also"]:
        return dict(answer=answer, error=None, tokens=reply.completion_tokens, reasoning=result["reasoning"],
                    verdict_correct=True, cited_rule_correct=True, severity_correct=True)
    return dict(answer=answer, error=error, tokens=reply.completion_tokens,
                reasoning=result.get("reasoning", reply.content) if isinstance(result, dict) else reply.content,
                verdict_correct=valid and answer["violation"] == case["violation"],
                cited_rule_correct=valid and sorted(answer["violated_policies"]) == cited,
                severity_correct=valid and answer["severity"] in case["severity"])


def all_correct(row):
    return all(row[key] for key in ("verdict_correct", "cited_rule_correct", "severity_correct"))


def metrics(rows, cases, group_sizes):
    n = len(rows)
    groups = defaultdict(list)
    for row in rows:
        groups[cases[row["case"]]["group"]].append(row)
    complete = [group for name, group in groups.items() if len(group) == group_sizes[name]]
    comparisons = [(row["answer"]["violation"], cases[row["case"]]["violation"])
                   for row in rows if row["answer"] is not None and not row["verdict_correct"]]
    return dict(cases=n,
                **{key: sum(row[key] for row in rows) / n
                   for key in ("verdict_correct", "cited_rule_correct", "severity_correct")},
                all_correct_groups=sum(all(map(all_correct, group)) for group in complete),
                complete_groups=len(complete),
                false_alarms=sum(actual is True and expected is False for actual, expected in comparisons),
                misses=sum(actual is False and expected is True for actual, expected in comparisons),
                review_overuse=sum(actual is None and expected is not None for actual, expected in comparisons),
                invalid_outputs=sum(row["error"] is not None for row in rows),
                cutoffs=sum(row["error"] == "cutoff" for row in rows),
                seconds_per_case=round(sum(row["seconds"] for row in rows) / n, 3),
                tokens_per_case=round(sum(row["tokens"] for row in rows) / n, 1))


def summary(output, rows, cases, prepared):
    lines = ["# Labeler setup comparison", ""]
    group_sizes = defaultdict(int)
    for case in cases.values():
        group_sizes[case["group"]] += 1
    setups = defaultdict(dict)
    for (model, level, prompt, case_id), row in rows.items():
        setups[model, level, prompt][case_id] = row
    for setup, group in setups.items():
        lines.extend([f"## {' / '.join(setup)}", "", dump(metrics(list(group.values()), cases, group_sizes)), ""])
        for case_id, row in group.items():
            if all_correct(row):
                continue
            case = cases[case_id]
            lines.extend([f"### Wrong case {case_id}", "",
                          f"Expected {dump([case['violation'], prepared[case_id][3], case['severity']])}",
                          f"Observed {dump(row['answer'])} {row['error'] or ''}", "",
                          str(row["reasoning"]), ""])
    lines.extend(["## Cross-model verdict agreement by setup", ""])
    for (left, a), (right, b) in combinations(setups.items(), 2):
        if left[0] == right[0]:
            continue
        shared = a.keys() & b.keys()
        agreed = [key for key in shared if a[key]["answer"] is not None and b[key]["answer"] is not None
                  and a[key]["answer"]["violation"] == b[key]["answer"]["violation"]]
        wrong = sum(not a[key]["verdict_correct"] for key in agreed)
        lines.append(f"- {' / '.join(left)} vs {' / '.join(right)} | agree {len(agreed)}/{len(shared)} "
                     f"| agree incorrectly {wrong}/{len(shared)}")
    temporary = output / ".summary.tmp"
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(output / "summary.md")


def recover(stream, fingerprint, keys):
    rows = {}
    stream.seek(0)
    while line := stream.readline():
        if not line.endswith(b"\n"):
            stream.seek(-len(line), os.SEEK_CUR)
            stream.truncate()
            break
        row = json.loads(line)
        key = tuple(row[field] for field in ("model", "level", "prompt", "case"))
        assert row["experiment"] == fingerprint and key in keys and key not in rows, "Results do not match experiment"
        rows[key] = row
    return rows


def run(output, models, load_model, *, cases=CASES, instructions=None, complete=chat_complete):
    instructions = prompts() if instructions is None else instructions
    cases_by_id = {case["id"]: case for case in cases}
    assert cases and instructions and len(cases_by_id) == len(cases)
    prepared = {key: prepare(case) for key, case in cases_by_id.items()}
    requests = {(model, level, name, key): annotation_messages(policy, visible, instruction=instruction)
                for model, levels in SETTINGS.items() for level in levels
                for (name, instruction), (key, (policy, visible, _, _)) in product(instructions.items(), prepared.items())}
    fingerprint = digest([models, SCHEMA, MAX_TOKENS, cases, [[*key, value] for key, value in requests.items()]])
    output.mkdir(parents=True, exist_ok=True)
    with (output / "results.jsonl").open("a+b") as stream:
        flock(stream, LOCK_EX | LOCK_NB)
        rows = recover(stream, fingerprint, requests)
        summary(output, rows, cases_by_id, prepared)
        for model in SETTINGS:
            pending = [key for key in requests if key[0] == model and key not in rows]
            if not pending:
                continue
            with load_model(model, models[model]) as (endpoint, alias):
                def ask(key):
                    _, level, prompt, case_id = key
                    options = ({"enable_thinking": level == "on"} if model == "qwen4"
                               else {"reasoning_effort": level})
                    started = monotonic()
                    reply = complete(endpoint, alias, requests[key], str(output / "responses.sqlite"),
                                     len(requests) * 3, max_tokens=MAX_TOKENS, response_format=SCHEMA,
                                     seed=int(digest([fingerprint, key])[:8], 16) & 0x7fffffff,
                                     chat_template_kwargs=options)
                    return key, reply, monotonic() - started

                with ThreadPoolExecutor(SLOTS) as pool:
                    for key, reply, elapsed in pool.map(ask, pending):
                        _, level, prompt, case_id = key
                        policy, _, ids, cited = prepared[case_id]
                        row = assess(reply, cases_by_id[case_id], policy, ids, cited)
                        row.update(model=model, level=level, prompt=prompt, case=case_id,
                                   seconds=round(elapsed, 3), experiment=fingerprint)
                        stream.write((dump(row) + "\n").encode())
                        stream.flush()
                        os.fsync(stream.fileno())
                        rows[key] = row
                        summary(output, rows, cases_by_id, prepared)
        return rows


def main():
    from smoke_g4 import serve

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llama-server", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    teachers = json.loads((ROOT / "configs/teachers.json").read_text())

    @contextmanager
    def load(name, model):
        with serve(args.llama_server, args.output, name, model, 18690, context_size=8192 * SLOTS + 4096,
                   offload=name in {"qwen4", "muse"}, reasoning="auto", slots=SLOTS) as endpoint:
            yield endpoint

    run(args.output, {name: teachers[name] for name in SETTINGS}, load)


if __name__ == "__main__":
    main()
