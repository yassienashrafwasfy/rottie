"""Score saved moderation stories and prepare or grade a blind review. Makes no model calls."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from itertools import combinations
import json
from pathlib import Path
import re
import sqlite3
from random import SystemRandom
from statistics import mean
import unicodedata
from uuid import uuid4

from export_reviewed import checked_rows, load_jsonl, safe_family
from false_alarm_check import wilson
from offline import case_labels, verdict, visible_conversation
from plan_pilot import BOT_PAIRS, HARD_NEGATIVES, IMAGE_STORIES, KEY_MESSAGES, MECHANISMS
from report_pilot import shortcut_report
from splits import assign_splits
from view_pilot import quoted


def rate(count, total):
    return f"{int(count)}/{total} ({count / total:.1%})" if total else "unavailable (0 eligible)"


def line_counts(counts, limit=None):
    return ", ".join(f"{key} ×{count}" for key, count in counts.most_common(limit)) or "none"


def usage(directory, records, accepted):
    calls = None
    database = directory / "batch_state.sqlite"
    if database.is_file():
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='usage'").fetchone():
                calls, = db.execute("SELECT SUM(requests) FROM usage").fetchone()
    qualifier = ""
    if calls is None and records and all("attempts" in record for record in records):
        calls = sum(sum(record["attempts"].values()) for record in records)
        qualifier = " (logged attempts; request retries and earlier family attempts may be missing)"
    if calls is not None and accepted:
        yield f"- Model calls per accepted story: {calls / accepted:.2f}{qualifier}"
    else:
        yield "- Model calls per accepted story: unavailable."
    gpu = directory / "gpu_seconds"
    wall = directory / "pilot_seconds"
    if gpu.is_file() and accepted:
        seconds = sum(map(float, gpu.read_text().split()))
        yield f"- GPU seconds per accepted story: {seconds / accepted:.2f} (recorded GPU time)."
    else:
        yield "- GPU seconds per accepted story: unavailable."
        if wall.is_file() and accepted:
            seconds = sum(map(float, wall.read_text().split()))
            yield f"- Pilot wall seconds per accepted story: {seconds / accepted:.2f}."


def flips(records):
    library = {**MECHANISMS, **HARD_NEGATIVES, **BOT_PAIRS, **IMAGE_STORIES}
    good = total = 0
    for record in records:
        item = library.get(record.get("mechanism_id"))
        if item is None:
            continue
        rule = item["rule"]
        cases = record["cases"]
        variants = {case["id"].removeprefix(record["family_id"] + "-"): case for case in cases}
        pairs = []
        if "anchor" in variants and "decisive_change" in variants:
            pairs.append((variants["anchor"], variants["decisive_change"]))
        pairs.extend(tuple(case_labels(case)) for case in cases if "opposing" in case)
        for pair in pairs:
            total += 1
            if {verdict(case["expected"]) for case in pair} != {"allow", "flag"}:
                continue
            flagged = next(case for case in pair if case["expected"]["violation"])
            rules = flagged["conversation"]["policy"]["rules"]
            good += any(rule in {number, rules.get(number, {}).get("key")}
                        for number in flagged["expected"]["violated_policies"])
    return good, total


def words(text):
    return re.findall(r"\w+(?:'\w+)?", text.casefold())


def ngrams(tokens, size):
    return zip(*(tokens[offset:] for offset in range(size)))


def key_wording(record):
    item = KEY_MESSAGES.get(record.get("mechanism_id"))
    if item is None:
        return None
    plan = record.get("plan", {})
    target = plan.get("target_text")
    names = {role: plan.get(field) for role, field in
             zip("SRO", ("target_speaker", "affected_speaker", "other_speaker"), strict=True)}
    return next((template for template in item["target"] if template.format_map(names) == target), "(unmatched)")


def variety(records):
    opens, ends, names = set(), set(), set()
    use, wording = Counter(), defaultdict(Counter)
    phrases = Counter()
    owners = defaultdict(set)
    for record in records:
        family = record["family_id"]
        mechanism = record.get("mechanism_id", "unknown")
        use[mechanism] += 1
        if target := key_wording(record):
            wording[mechanism][target] += 1
        family_grams = set()
        for case in record["cases"]:
            turns = case["conversation"]["turns"]
            roster = {turn["speaker"].casefold() for turn in turns}
            names.update(roster)
            messages = [tuple("member" if word in roster else word for word in words(turn["text"])) for turn in turns]
            opens.add(messages[0])
            ends.add(messages[-1])
            grams = frozenset(gram for message in messages for gram in ngrams(message, 3))
            if grams:
                owners[grams].add(family)
                family_grams.update(grams)
        phrases.update(family_grams)

    # Two chats are near duplicates at trigram Jaccard >= 0.8. A shared prefix
    # under one global gram order is necessary for reaching that threshold.
    postings = defaultdict(list)
    groups = list(owners)
    duplicates = set()
    for index, grams in enumerate(groups):
        families = owners[grams]
        duplicates.update(combinations(sorted(families), 2))
        prefix = sorted(grams, key=lambda gram: (phrases[gram], gram))[:len(grams) // 5 + 1]
        candidates = {other for gram in prefix for other in postings[gram]}
        for other in candidates:
            prior = groups[other]
            if 5 * len(prior & grams) >= 4 * len(prior | grams):
                duplicates.update(tuple(sorted((a, b))) for a in families for b in owners[prior] if a != b)
        for gram in prefix:
            postings[gram].append(index)
    repeated = Counter({" ".join(gram): count for gram, count in phrases.items() if count > 1})
    yield f"- Near-duplicate family pairs: {len(duplicates)} (trigram Jaccard ≥ 0.8; chats under three words omitted)."
    yield f"- Trigrams repeated across stories: {len(repeated)}. Most frequent: {line_counts(repeated, 8)}."
    yield f"- Distinct names: {len(names)}. Distinct openings: {len(opens)}. Distinct last messages: {len(ends)}."
    yield f"- Mechanism use: {line_counts(use)}."
    for mechanism, counts in sorted(wording.items()):
        yield f"- Key wording use {mechanism}: {line_counts(counts)}."


def shortcuts(records, rows):
    results = [line.removeprefix("- ") for line in shortcut_report(rows)]
    important = [line for line in results if "LEAK" in line or "AUC" in line or line.startswith("synthetic ")]
    yield f"- Existing checks: {len(results)} results, {sum('LEAK' in line for line in results)} leaks."
    yield from (f"- {line}" for line in important)
    features = defaultdict(list)
    wording = defaultdict(Counter)
    for record in records:
        key = key_wording(record)
        for chat in record["cases"]:
            for case in case_labels(chat):
                label = verdict(case["expected"])
                turns = case["conversation"]["turns"]
                text = " ".join(turn["text"] for turn in turns)
                features[label].append((len(turns), len(words(text)),
                                        sum(unicodedata.category(char) == "So" for char in text),
                                        text.count("?"), len({turn["speaker"] for turn in turns})))
                if key:
                    wording[record["mechanism_id"], key][label] += 1
    for label, samples in sorted(features.items()):
        turns, length, emoji, questions, speakers = map(mean, zip(*samples, strict=True))
        yield (f"- {label} means ({len(samples)} chats): {turns:.1f} turns, {length:.1f} words, "
               f"{emoji:.2f} emoji/symbols, {questions:.2f} question marks, {speakers:.1f} speakers.")
    if wording:
        mixed = sum(counts["allow"] > 0 and counts["flag"] > 0 for counts in wording.values())
        one_sided = Counter({f"{mechanism} {text}": counts["allow"] + counts["flag"]
                             for (mechanism, text), counts in wording.items()
                             if bool(counts["allow"]) != bool(counts["flag"])})
        yield (f"- Key-message wording: {mixed}/{len(wording)} wordings appear with both verdicts. "
               f"Largest one-sided groups: {line_counts(one_sided, 5)}.")


def blind_sheet(records, directory):
    sheet, key = directory / "blind.md", directory / "key.json"
    if sheet.exists() and key.exists():
        return "Existing blind.md and key.json retained."
    if sheet.exists() or key.exists():
        raise ValueError("Expected both blind.md and key.json or neither")
    cases = [case for record in records for original in record["cases"] for case in case_labels(original)]
    rng = SystemRandom()
    rng.shuffle(cases)
    entries = {}
    lines = ["# Blind review", "", "Record your verdict, rule ID, fit, naturalness and notes for each chat."]
    for case in cases:
        random_id = uuid4().hex
        conversation = case["conversation"]
        policy = conversation["policy"]
        rules = [f"{number}. {entry['text']}" for number, entry in policy["rules"].items()]
        rng.shuffle(rules)
        rules.insert(0, policy["rendered"].splitlines()[0])
        visible = json.loads(visible_conversation(conversation, image_briefs=True))
        chat = []
        for turn in visible["turns"]:
            marks = " [target]" if turn["id"] == visible["target_turn"] else ""
            if turn.get("reply_to"):
                marks += f" [reply to {turn['reply_to']}]"
            chat.append(f"{turn['id']} {turn['speaker']}{marks}: {turn['text']}")
            chat.extend(f"  Image brief: {image['description']}" +
                        (f" [text: {image['text_in_image']}]" if image.get("text_in_image") else "")
                        for image in turn.get("images", ()))
            chat.extend(turn.get("attachments", ()))
        lines.extend(["", f"## {random_id}", "", "**Rules**", "", quoted("\n".join(rules)), "",
                      "**Chat**", "", quoted("\n".join(chat))])
        assessment = case["expected"]
        entries[random_id] = {"case_id": case["id"], "verdict": verdict(assessment),
                              "rule": assessment["violated_policies"] + assessment["applicable_exceptions"],
                              "assessment": assessment, "chat": chat, "rules": rules}
    with key.open("x", encoding="utf-8") as stream:
        json.dump(entries, stream, indent=2, ensure_ascii=False)
    with sheet.open("x", encoding="utf-8") as stream:
        stream.write("\n".join(lines) + "\n")
    return f"Wrote blind.md and key.json for {len(cases)} chats."


def rule_set(value):
    if value is None or value == "":
        return set()
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or any(not isinstance(rule, str) for rule in value):
        raise ValueError("rule must be a rule ID, a list of rule IDs or null")
    return {rule.strip().upper() for rule in value if rule.strip()}


def grade(key, answers):
    if not isinstance(answers, dict) or not answers or not answers.keys() <= key.keys():
        raise ValueError("Answers must contain one or more IDs from key.json")
    scores = Counter()
    disagreements = []
    for random_id, answer in answers.items():
        expected = key[random_id]
        if (not isinstance(answer, dict) or set(answer) != {"verdict", "rule", "fits_brief", "natural", "note"}
                or answer["verdict"] not in {"allow", "flag", "review"} or type(answer["fits_brief"]) is not bool
                or type(answer["natural"]) is not int or not 1 <= answer["natural"] <= 5
                or not isinstance(answer["note"], str)):
            raise ValueError(f"Invalid answer for {random_id}")
        same_verdict = answer["verdict"] == expected["verdict"]
        same_rule = rule_set(answer["rule"]) == rule_set(expected["rule"])
        scores.update({"Verdict": same_verdict, "Rule": same_rule, "Verdict and rule": same_verdict and same_rule})
        if not (same_verdict and same_rule and answer["fits_brief"]):
            disagreements.append((random_id, answer, expected))
    total = len(answers)
    yield "# Blind review agreement"
    yield ""
    yield f"- Coverage: {total}/{len(key)} chats. Fits brief: {rate(sum(a['fits_brief'] for a in answers.values()), total)}. " \
          f"Mean naturalness: {mean(a['natural'] for a in answers.values()):.2f}/5."
    for name, score in scores.items():
        low, high = wilson(score, total)
        yield f"- {name}: {rate(score, total)} (95% Wilson interval {low:.1%}–{high:.1%})."
    for random_id, answer, expected in disagreements:
        yield f"\n## {random_id}\n"
        yield quoted("\n".join([*expected["rules"], "", *expected["chat"], "",
                              "Your answer: " + json.dumps(answer, ensure_ascii=False),
                              "Stored answer: " + json.dumps(expected["assessment"], ensure_ascii=False)]))


def score(directory):
    checkpoints = list(load_jsonl(directory / "families.jsonl", allow_partial=True))
    latest = {record["family_id"]: record for record in checkpoints}
    accepted = [r for r in latest.values() if r.get("cases") and safe_family(r)]
    failures = Counter(r.get("failure_reason", r.get("failure", "unknown stage: failed acceptance"))
                       for r in checkpoints if not (r.get("cases") and safe_family(r)))
    attempts = Counter()
    for record in checkpoints:
        attempts.update(record.get("failure_reasons", {}))
    yield "# Run score"
    yield ""
    yield "## Pass rate"
    yield ""
    yield f"- Accepted stories: {rate(len(accepted), len(latest))} across latest checkpoints."
    yield f"- dropped_disputed: {sum(bool(r.get('dropped_disputed')) for r in latest.values())}."
    yield f"- Failed checkpoints by stage and reason: {line_counts(failures)}."
    yield f"- Failed attempts by stage and reason: {line_counts(attempts)}."
    yield from usage(directory, checkpoints, len(accepted))
    yield "\n## Flip rate\n"
    yield f"- Allow/flag pairs citing their mechanism rule: {rate(*flips(accepted))}."
    yield "\n## Variety\n"
    yield from variety(accepted)
    yield "\n## Shortcuts\n"
    splits = assign_splits((case for record in accepted for case in record["cases"]), 0)
    yield from shortcuts(accepted, checked_rows(accepted, splits))
    yield "\n## Blind review\n"
    yield blind_sheet(accepted, directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--answers", type=Path)
    args = parser.parse_args()
    if args.answers:
        report = grade(json.loads((args.run_dir / "key.json").read_text()), json.loads(args.answers.read_text()))
    else:
        report = score(args.run_dir)
    print("\n".join(report))


if __name__ == "__main__":
    main()
