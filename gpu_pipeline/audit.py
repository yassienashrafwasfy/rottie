"""Write a deterministic, stratified manual review sample of finished chats."""

import argparse
from collections import Counter, defaultdict
from heapq import heappush, heapreplace
import json
from pathlib import Path
from random import Random

from export_reviewed import load_jsonl, safe_family
from offline import ANSWER_FIELDS, case_labels, verdict, visible_conversation
from real_sources import digest, write_jsonl


def finished_cases(paths, *, allow_partial=False):
    for path in paths:
        for record in load_jsonl(path, allow_partial=allow_partial):
            if not safe_family(record):
                continue
            if "cases" in record:
                for case in record["cases"]:
                    case = {**case, "story_kind": case.get("story_kind", record.get("story_kind", "plain")),
                            "annotator_model": case.get("annotator_model") or record.get("teachers", {}).get("annotator")}
                    yield from case_labels(case)
            elif "conversation" in record and "expected" in record:
                yield from case_labels(record)


def stratified(cases, count, seed):
    assert count > 0
    candidates = defaultdict(list)
    sizes = Counter()
    for case in cases:
        key = (case.get("source", "synthetic"), case.get("story_kind") or "none", verdict(case["expected"]))
        sizes[key] += 1
        rank = -int(digest([seed, case["id"]]), 16)
        group = candidates[key]
        candidate = (rank, sizes[key], case)
        if len(group) < count:
            heappush(group, candidate)
        elif rank > group[0][0]:
            heapreplace(group, candidate)
    rng = Random(seed)
    keys = sorted(sizes)
    rng.shuffle(keys)
    total = sizes.total()
    assert total >= count, f"Need {count} finished chats, found {total}"
    allocation = dict.fromkeys(keys, int(len(keys) <= count))
    for _ in range(count - sum(allocation.values())):
        key = max((key for key in keys if allocation[key] < sizes[key]),
                  key=lambda key: count * sizes[key] - total * allocation[key])
        allocation[key] += 1
    sampled = [(key, case) for key in keys
               for _, _, case in sorted(candidates[key], reverse=True)[:allocation[key]]]
    rng.shuffle(sampled)
    return sampled


def write_audit(cases, output, seed, *, count=100):
    sample = stratified(cases, count, seed)
    assert len({case["id"] for _, case in sample}) == count
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    lines = ["# Moderation audit", "", "Record agree or disagree in audit.jsonl.", ""]
    for (source, kind, answer), case in sample:
        conversation = case["conversation"]
        assessment = case["expected"]
        chat = json.loads(visible_conversation(conversation, image_briefs=True))
        serialized = json.dumps(chat, ensure_ascii=False, indent=2)
        lines.extend([f"## {case['id']}", "", f"{source} / {kind} / {answer}", "", "**Rules**", "",
                      *("    " + line for line in conversation["policy"]["rendered"].splitlines()),
                      "", "**Chat**", "", *("    " + line for line in serialized.splitlines()),
                      "", "**Answer**", "",
                      "    " + json.dumps({key: assessment[key] for key in ANSWER_FIELDS}, ensure_ascii=False),
                      "", "**Reason**", "", *("    " + line for line in assessment["reason"].splitlines()), ""])
    with (output / "audit.md").open("w", encoding="utf-8") as stream:
        stream.write("\n".join(lines))
    write_jsonl(output / "audit.jsonl", ({"case_id": case["id"], "decision": None} for _, case in sample))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("input", nargs="+", type=Path)
    parser.add_argument("--seed", default=0, type=int)
    args = parser.parse_args()
    write_audit(finished_cases(args.input), args.output, args.seed)


if __name__ == "__main__":
    main()
