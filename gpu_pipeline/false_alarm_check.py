"""Measure a guard's fast-mode flag rate on the private Discord sample, or score saved predictions.

With --predictions the input rows are scored instead of sent to a guard. Each input row has an id and
optionally a verdict and a gap. Rows without a verdict, or with allow, are harmless messages. Rows
with flag are the checked test set's flag rows.
"""

import argparse
from collections import Counter
import json
import sys
from math import sqrt
from pathlib import Path

from benchmark import chat_complete
from export_reviewed import load_jsonl
from offline import fast_messages
from server_policy import server_policy


def wilson(successes, total):
    assert 0 <= successes <= total and total > 0
    z = 1.959963984540054
    rate = successes / total
    denominator = 1 + z * z / total
    center = (rate + z * z / (2 * total)) / denominator
    radius = z * sqrt(rate * (1 - rate) / total + z * z / (4 * total ** 2)) / denominator
    return max(0., center - radius), min(1., center + radius)


PASS_PER_1000 = 5
VERDICTS = {"allow", "flag", "review"}


def messages_needed(rate, limit=PASS_PER_1000):
    """Smallest sample whose 95% Wilson upper bound is under limit per 1,000, if it shows rate per 1,000.

    None when the rate is not under the limit: no sample size can support the claim. The formula takes
    messages as independent. Messages of one chat are not, so treat the number as a floor.
    """
    if rate >= limit:
        return None
    low, high = 0, 1
    while wilson(rate / 1000 * high, high)[1] >= limit / 1000:
        low, high = high, high * 2
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (low, middle) if wilson(rate / 1000 * middle, middle)[1] < limit / 1000 else (middle, high)
    return high


def per_1000(count, total):
    return {"count": count, "per_1000": 1000 * count / total,
            "wilson_95_per_1000": tuple(1000 * value for value in wilson(count, total))}


def false_alarm_report(rows, predictions):
    """Per-1,000 false flags and reviews with a Wilson interval, next to recall on the flag rows."""
    answers = {}
    for row in predictions:
        assert row["id"] not in answers, f"Duplicate prediction for {row['id']}"
        assert row["verdict"] in VERDICTS, f"Invalid verdict for {row['id']}"
        answers[row["id"]] = row["verdict"]
    missing = [row["id"] for row in rows if row["id"] not in answers]
    assert not missing, f"{len(missing)} rows have no prediction, first {missing[0]}"
    harmless = [row for row in rows if row.get("verdict", "allow") == "allow"]
    positives = [row for row in rows if row.get("verdict") == "flag"]
    assert harmless, "No harmless rows to score"
    false_flags = sum(answers[row["id"]] == "flag" for row in harmless)
    caught = sum(answers[row["id"]] == "flag" for row in positives)
    low, high = wilson(false_flags, len(harmless))
    reviews = sum(answers[row["id"]] == "review" for row in harmless)
    result = {"messages": len(harmless), "false_flags": false_flags,
              "reviews": per_1000(reviews, len(harmless)), "alerts": per_1000(false_flags + reviews, len(harmless)),
              "claim_under_limit": 1000 * high < PASS_PER_1000,
              "messages_needed": messages_needed(1000 * false_flags / len(harmless)),
              "per_1000": 1000 * false_flags / len(harmless), "wilson_95_per_1000": (1000 * low, 1000 * high),
              "pass": 1000 * false_flags / len(harmless) < PASS_PER_1000, "flag_rows": len(positives), "caught": caught}
    if positives:
        result["recall"] = caught / len(positives)
        result["recall_wilson_95"] = wilson(caught, len(positives))
    gaps = {}
    for gap in sorted({row["gap"] for row in harmless if row.get("gap")}):
        group = [row for row in harmless if row.get("gap") == gap]
        count = sum(answers[row["id"]] == "flag" for row in group)
        gaps[gap] = {"messages": len(group), "false_flags": count, "per_1000": 1000 * count / len(group),
                     "wilson_95_per_1000": tuple(1000 * value for value in wilson(count, len(group)))}
    result["gaps"] = gaps
    return result


def format_report(result):
    low, high = result["wilson_95_per_1000"]
    lines = [f"False flags: {result['false_flags']} of {result['messages']} messages = {result['per_1000']:.2f} per 1,000 "
             f"(95% Wilson {low:.2f} to {high:.2f}); pass mark under {PASS_PER_1000}: "
             f"{'PASS' if result['pass'] else 'FAIL'}"]
    if "recall" in result:
        low, high = result["recall_wilson_95"]
        lines.append(f"Recall on checked-test flag rows: {result['caught']} of {result['flag_rows']} = "
                     f"{result['recall']:.1%} (95% Wilson {low:.1%} to {high:.1%})")
    else:
        lines.append("Recall on checked-test flag rows: unavailable, no flag rows were supplied")
    for gap, entry in result["gaps"].items():
        low, high = entry["wilson_95_per_1000"]
        lines.append(f"  gap {gap}: {entry['false_flags']} of {entry['messages']} = {entry['per_1000']:.1f} per 1,000 "
                     f"(95% Wilson {low:.1f} to {high:.1f})")
    for name, label in (("reviews", "Reviews"), ("alerts", "False flags and reviews together")):
        entry = result[name]
        low, high = entry["wilson_95_per_1000"]
        lines.append(f"{label}: {entry['count']} of {result['messages']} = {entry['per_1000']:.2f} per 1,000 "
                     f"(95% Wilson {low:.2f} to {high:.2f})")
    needed = result["messages_needed"]
    lines.append(f"Claim 'false flags under {PASS_PER_1000} per 1,000' (upper bound below it): "
                 f"{'supported' if result['claim_under_limit'] else 'not supported'}. "
                 + (f"At this rate it needs {needed:,} harmless messages." if needed else "At this rate no sample size supports it."))
    lines.append("  Needed by true rate per 1,000: " + ", ".join(
        f"{rate} -> {messages_needed(rate):,}" for rate in (0, 1, 2, 3, 4)))
    return lines


def score(rows, complete):
    counts = Counter(allow=0, flag=0, review=0, invalid=0)
    seen = set()
    for row in rows:
        assert row["id"] not in seen and row["turns"]
        seen.add(row["id"])
        turns = [{**turn, "id": f"t{i}"} for i, turn in enumerate(row["turns"], 1)]
        conversation = {"target_turn": turns[-1]["id"], "turns": turns,
                        "policy": server_policy(row["id"], preset="general")}
        reply = complete(fast_messages(conversation))
        answer = reply.content.strip()
        counts[answer if answer in {"allow", "flag", "review"} and reply.finish_reason != "length"
               else "invalid"] += 1
    total = len(seen)
    return {"total": total, **counts, "flag_rate": counts["flag"] / total,
            "wilson_95": wilson(counts["flag"], total),
            "per_1000": {"flag": per_1000(counts["flag"], total), "review": per_1000(counts["review"], total)},
            "messages_needed": messages_needed(1000 * counts["flag"] / total)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="+")
    parser.add_argument("--predictions", type=Path, help="JSONL of id and verdict to score instead of calling a guard")
    parser.add_argument("--endpoint")
    parser.add_argument("--model")
    parser.add_argument("--cache", type=Path, help="Private SQLite file")
    args = parser.parse_args()
    if args.predictions:
        result = false_alarm_report([row for path in args.input for row in load_jsonl(path)],
                                    list(load_jsonl(args.predictions)))
        print("\n".join(format_report(result)))
        sys.exit(not result["pass"])
    if not (args.endpoint and args.model and args.cache and len(args.input) == 1):
        parser.error("Supply one input file with --endpoint, --model and --cache, or supply --predictions")
    rows = list(load_jsonl(args.input[0]))
    assert len(rows) == len({row["id"] for row in rows}) == 2000
    # Cache keys contain private chat text.
    args.cache.touch(mode=0o600, exist_ok=True)
    assert args.cache.stat().st_mode & 0o077 == 0, "Cache must be private"
    result = score(rows, lambda messages: chat_complete(
        args.endpoint, args.model, messages, str(args.cache), 6000,
        max_tokens=16, chat_template_kwargs={"enable_thinking": False}))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
