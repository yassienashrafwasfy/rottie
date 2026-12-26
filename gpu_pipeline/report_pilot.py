"""Summarize a private pilot run without publishing its raw records."""

import argparse
import json
import sqlite3
from contextlib import closing
from collections import Counter, defaultdict
from pathlib import Path
from itertools import chain

from counterfactual import name_balance
from quality_inputs import STATES
from export_reviewed import checked_rows, load_jsonl, safe_family
from generate_pilot import IDENTICAL_VARIANT, SAFETY_REJECTION
from mix import mix_plan
from image_story import IMAGE_SHARE, STORY_KIND
from evidence_score import add_counts, metrics
from server_policy import flippable_rules
from surface import DISGUISES, FORMATS
from plan_pilot import MECHANISMS, PAIR_KIND_NAME, PAIRS_SHARE, PILOT, STORY_KINDS
from offline import CheckError, case_labels, check_assessment, export, image_slots, prefix_cases, verdict, visible_conversation
from assessment_v3 import is_consent_story
from splits import assign_splits


from shortcut_check import discord_turn_reference, metadata_report, realism_report, shortcut_rows, word_diagnostics
from writer_note_check import family_notes


def shortcut_report(exported, *, prepared=False):
    from shortcut_check import LIMIT, auc, balance_report
    from sklearn.model_selection import GroupKFold

    sources = defaultdict(list)
    rows = exported if prepared else list(shortcut_rows(exported))
    for message, _ in chain(balance_report(rows), metadata_report(rows)):
        yield f"- {message}"
    for row in rows:
        if row["verdict"] != "review":
            sources[row["source"]].append(row)
    for source, rows in sorted(sources.items()):
        labels = [row["label"] for row in rows]
        groups = [row["group"] for row in rows]
        if len(set(groups)) < 5 or any(len({labels[i] for i in train}) != 2
                                      for train, _ in GroupKFold(5).split(labels, labels, groups)):
            yield f"- {source}: {len(rows)} chats, insufficient grouped labels for five-fold AUC"
            continue
        try:
            scores = {field: auc(rows, field) for field in LIMIT}
        except ValueError as error:
            if not any(message in str(error) for message in ("empty vocabulary", "After pruning")):
                raise
            yield f"- {source}: {len(rows)} chats, insufficient vocabulary for five-fold AUC"
            continue
        leak = source == "synthetic" and any(scores[field] > LIMIT[field] for field in LIMIT)
        yield (f"- {source}: {len(rows)} chats, {sum(labels) / len(labels):.0%} flagged, word-count AUC "
               f"target {scores['target']:.2f}, whole chat {scores['chat']:.2f}{'  LEAK' if leak else ''}")
    if not sources:
        yield "- No exported allow or flag chats."


def position_report(records):
    """Evidence F1 of rules that read nothing: the last message and one earlier message picked by place."""
    scores = defaultdict(lambda: [0, 0, 0])
    back = Counter()
    for family in records:
        for case in family["cases"]:
            expected = case["expected"]
            gold = ({item["ref"] for item in expected["evidence"]} if "evidence" in expected
                    else set(expected.get("evidence_turns", ())))
            if not gold:
                continue
            turns = case["conversation"]["turns"]
            end = next(i for i, turn in enumerate(turns) if turn["id"] == case["conversation"]["target_turn"])
            target = turns[end]
            other = next((turn["id"] for turn in reversed(turns[:end])
                          if turn["speaker"] != target["speaker"] and not turn.get("deleted")), None)
            earlier = [end - i for i, turn in enumerate(turns[:end]) if turn["id"] in gold]
            distance = max(earlier, default=0)
            groups = [verdict(expected)]
            for limit in (4, 9):
                if distance >= limit:
                    back[limit] += 1
                    groups.append(f"evidence {limit}+ turns back")
            back["all"] += 1
            for name, parent in (("last other speaker", other), ("reply parent, else last other", target.get("reply_to") or other)):
                for group in groups:
                    add_counts(scores[name, group], {target["id"], parent} - {None}, gold)
    lines = ["## Position baseline (no reading)", "",
             "A model's evidence score only means something above these. Scored against the teacher labels.", ""]
    if not back:
        return [*lines, "No cited evidence."]
    lines.append(f"- Cited chats: {back['all']}; evidence 4+ turns back: {back[4] / back['all']:.0%}; "
                 f"9+ turns back: {back[9] / back['all']:.0%}")
    lines.extend(f"- {name}, {group}: F1 {metrics(counts)['f1']:.3f}" for (name, group), counts in sorted(scores.items()))
    return lines


def surface_report(records):
    """Accepted families per surface change and disguise method."""
    counts = Counter(name for record in records for name in record.get("surface") or ())
    disguised = sum(any(name in DISGUISES["methods"] for name in record.get("surface") or ()) for record in records)
    changed = sum(any(name in ("discord", "telegram") for name in record.get("surface") or ()) for record in records)
    total = len(records) or 1
    lines = ["## Surface changes", "",
             f"- Disguised families: {disguised} of {len(records)} ({disguised / total:.0%}, planned {DISGUISES['share_of_chats']:.0%})",
             f"- Families with chat formats: {changed} of {len(records)} ({changed / total:.0%}, planned {FORMATS['share_of_chats']:.0%})"]
    lines.extend(f"- {name}: {counts[name]}" for name in [*DISGUISES["methods"], *sorted(set(counts) - set(DISGUISES["methods"]))])
    return lines


def flip_report(records):
    """Chats exported with both verdicts under opposing server rules."""
    totals = defaultdict(Counter)
    for record in records:
        source = totals[record.get("story_kind", "unknown")]
        chats = defaultdict(set)
        for case in record["cases"]:
            key = json.dumps(case["conversation"]["turns"], sort_keys=True)
            for label in case_labels(case):
                chats[key].add(verdict(label["expected"]))
            reversible = set(flippable_rules(case["conversation"]["policy"]))
            # A chat can flip when it is flagged under a reversible rule, or was already labeled under two policies.
            if reversible & set(case["expected"].get("violated_policies", ())):
                chats[key].add("can")
        for verdicts in chats.values():
            both = len(verdicts - {"can"}) > 1
            source["chats"] += 1
            source["can"] += both or "can" in verdicts
            source["both"] += both
    lines = ["## Chats under opposing rules", "", "| Kind | Chats | Can flip | Both verdicts | Share of can |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for name, row in sorted(totals.items()):
        share = f"{row['both'] / row['can']:.0%}" if row["can"] else "none"
        lines.append(f"| {name} | {row['chats']} | {row['can']} | {row['both']} | {share} |")
    return lines


def grounding_report(records):
    """Use the export validator and count unverified archives separately."""
    counts = Counter()
    failures = Counter()
    valid_families = []
    for family in records:
        blocked = False
        for case in family["cases"]:
            try:
                labels = [*case_labels(case), *prefix_cases(case)]
            except CheckError as error:
                failures[str(error)] += 1
                blocked = True
                continue
            for label in labels:
                expected = label["expected"]
                if "assessment_version" not in expected:
                    counts["legacy v2"] += 1
                    continue
                if expected.get("evidence_status") == "unverified":
                    counts["unverified migration"] += 1
                    blocked = True
                    continue
                conversation = label["conversation"]
                view = json.loads(visible_conversation(conversation, guard=True, grounded_ids=True))
                try:
                    check_assessment(expected, conversation["policy"], conversation=conversation, view=view,
                                     consent_story=is_consent_story({**family, **label}))
                except CheckError as error:
                    failures[str(error)] += 1
                    blocked = True
                else:
                    counts["verified v3"] += 1
                    counts["teacher-labeled prefixes"] += "prefix_target" in label
        if not blocked:
            valid_families.append(family)
    lines = ["## Fixed grounding checks", "",
             *(f"- {name}: {count}" for name, count in sorted(counts.items())),
             f"- Failed checks: {sum(failures.values())}",
             *(f"  - {reason}: {count}" for reason, count in sorted(failures.items()))]
    return lines, valid_families


def report(records):
    families = cases = rejected = dropped_disputed = 0
    timed_families = 0
    elapsed = 0.0
    opposing = pending = text_labels = prefixes = 0
    labeled_cases = []
    counts = {key: Counter() for key in ("topic", "verdict", "intent", "severity", "policy", "turns", "failure")}
    reasons = Counter()
    writers = defaultdict(Counter)
    mechanisms = defaultdict(Counter)
    rules = defaultdict(Counter)
    kinds = defaultdict(Counter)
    gaps = defaultdict(Counter)
    pictures = {}
    failed_attempts = []
    surviving_states = Counter()
    dropped_states = defaultdict(Counter)
    consent_disagreements = defaultdict(Counter)
    state_agreement = defaultdict(Counter)
    lengths = {name: Counter() for name in PILOT["lengths"]}
    for record in records:
        diagnostics = record.get("diagnostics", {})
        for state, reason in record.get("dropped_consent_states", diagnostics.get("dropped_consent_states", {})).items():
            dropped_states[state][reason["failure"] if isinstance(reason, dict) else reason] += 1
        for state, reasons_for_state in record.get("consent_disagreements", diagnostics.get("consent_disagreements", {})).items():
            consent_disagreements[state].update(reasons_for_state)
        for state, result in record.get("consent_state_agreement", diagnostics.get("consent_state_agreement", {})).items():
            state_agreement[state][result["agrees"]] += 1
        attempts = dict(record.get("failure_reasons", {}))
        if "failure_reason" in record:
            attempts.setdefault(record["failure_reason"], 1)
        reasons.update(attempts)
        failed_attempts.extend((record.get("family_id", "Unknown"), reason, count)
                               for reason, count in attempts.items())
        accepted = safe_family(record) and bool(record.get("cases"))
        kinds[record.get("story_kind", "unknown")]["stories"] += 1
        kinds[record.get("story_kind", "unknown")]["accepted"] += accepted
        if gap := record.get("gap"):
            gaps[gap]["stories"] += 1
            gaps[gap]["accepted"] += accepted
        mechanism_id = record.get("mechanism_id")
        rule = record.get("rule") or MECHANISMS.get(mechanism_id, {}).get("rule")
        disputed = bool(record.get("dropped_disputed"))
        if rule:
            rules[rule].update(stories=1, accepted=int(accepted), dropped_disputed=int(disputed))
        if mechanism_id:
            mechanisms[mechanism_id]["stories"] += 1
            if accepted:
                mechanisms[mechanism_id]["accepted"] += 1
        writer = writers[record.get("teachers", {}).get("writer", "Unknown")]
        writer["families"] += 1
        families += accepted
        rejected += not accepted
        dropped_disputed += disputed
        if "elapsed_seconds" in record:
            elapsed += record["elapsed_seconds"]
            timed_families += 1
        bucket = record.get("length")
        if bucket is None and record.get("cases"):
            anchor_count = len(record["cases"][0]["conversation"]["turns"])
            bucket = next((
                name for name, limits in PILOT["lengths"].items()
                if limits["min_turns"] <= anchor_count <= limits["max_turns"]
            ), None)
        length = lengths.setdefault(bucket or "unknown", Counter())
        length["families"] += 1
        if not accepted:
            length["failures"] += 1
            writer["failures"] += 1
            counts["failure"][record.get("failure", "Rejected review").splitlines()[0]] += 1
            continue
        for case in record["cases"]:
            cases += 1
            labeled_cases.append(case)
            if state := case.get("consent_state"):
                surviving_states[state] += 1
            assessment = case["expected"]
            if record.get("gap"):
                gaps[record["gap"]]["cases"] += 1
                gaps[record["gap"]]["flags"] += verdict(assessment) == "flag"
            conversation = case["conversation"]
            length["cases"] += 1
            counts["topic"].update(assessment["categories"])
            counts["verdict"][verdict(assessment)] += 1
            counts["intent"][assessment["intent"]] += 1
            counts["severity"][assessment["severity"]] += 1
            counts["policy"][conversation["policy"]["preset"]] += 1
            opposing += "opposing" in case
            pictures.update((slot["slot_id"], slot) for slot in image_slots(conversation))
            awaits_images = record.get("story_kind") == STORY_KIND or bool(image_slots(conversation))
            pending += awaits_images
            prefix_count = len(case.get("prefix_labels", ()))
            prefixes += prefix_count
            text_labels += 0 if awaits_images else 1 + ("opposing" in case) + prefix_count
            counts["turns"][str(len(conversation["turns"]))] += 1

    yield "# Pilot summary"
    yield ""
    yield f"- Families processed: {families}"
    yield f"- Families rejected: {rejected}"
    yield f"- dropped_disputed: {dropped_disputed}"
    yield f"- Dropped consent states: {sum(sum(reasons.values()) for reasons in dropped_states.values())}"
    for title, by_state in (("Dropped consent states by state", dropped_states),
                            ("Blind consent disagreements by state", consent_disagreements)):
        if by_state:
            yield ""
            yield f"### {title}"
            yield ""
            for state, details in sorted(by_state.items()):
                yield f"- {state}: {sum(details.values())}"
                for reason, count in sorted(details.items()):
                    yield f"  - {reason}: {count}"
    if state_agreement:
        yield ""
        yield "### Blind consent state agreement"
        yield ""
        yield "| Family state | Agree | Disagree | Agreement |"
        yield "| --- | ---: | ---: | ---: |"
        for state, counts_by_agreement in sorted(state_agreement.items()):
            agree, disagree = counts_by_agreement[True], counts_by_agreement[False]
            yield f"| {state} | {agree} | {disagree} | {agree / (agree + disagree):.0%} |"
        yield ""
    yield f"- Assessments collected: {cases + opposing + prefixes}"
    yield f"- Synthetic text labels: {text_labels}. {mix_plan(text_labels)}"
    yield f"- Opposing-policy labels: {opposing}"
    if prefixes:
        yield f"- Teacher-labeled earlier prefixes: {prefixes}"
    yield f"- Chats with pending images: {pending}"
    for label, reason in (("Identical-variant", IDENTICAL_VARIANT),
                          ("Sexualization of a minor", SAFETY_REJECTION)):
        count = sum(value for key, value in reasons.items()
                    if key == reason or key.endswith(f": {reason}"))
        yield f"- {label} rejections: {count}"
    if timed_families:
        yield f"- Checkpointed processing time: {elapsed:.3f} seconds across {timed_families}/{families + rejected} families"
        if elapsed and timed_families == families:
            yield f"- Collected assessments per processing hour: {3600 * (cases + opposing + prefixes) / elapsed:.1f}"
    if writers:
        yield ""
        yield "## Writers"
        yield ""
        yield "| Writer | Families | Failures |"
        yield "| --- | ---: | ---: |"
        for model, writer in sorted(writers.items()):
            model = model.replace("|", r"\|")
            yield f"| {model} | {writer['families']} | {writer['failures']} |"
    yield ""
    yield "## Story kinds"
    yield ""
    yield "| Kind | Stories | Share | Planned share | Accepted families | Share of accepted |"
    yield "| --- | ---: | ---: | ---: | ---: | ---: |"
    accepted_total = sum(kind["accepted"] for kind in kinds.values())
    for name, kind in sorted(kinds.items()):
        # Image stories and attack pairs take their shares first. The other kinds share what is left.
        planned = (f"{STORY_KINDS[name]['share'] * (1 - IMAGE_SHARE - PAIRS_SHARE):.1%}" if name in STORY_KINDS
                   else f"{IMAGE_SHARE:.1%}" if name == STORY_KIND else f"{PAIRS_SHARE:.1%}" if name == PAIR_KIND_NAME else "none")
        yield (f"| {name} | {kind['stories']} | {kind['stories'] / (families + rejected):.1%} | {planned} | {kind['accepted']} | "
               f"{kind['accepted'] / accepted_total if accepted_total else 0:.1%} |")
    if surviving_states or "consent" in kinds:
        yield ""
        yield "## Surviving consent states"
        yield ""
        yield "| State | Surviving assessments |"
        yield "| --- | ---: |"
        for state in STATES:
            yield f"| {state} | {surviving_states[state]} |"
    if gaps:
        yield ""
        yield "## Gap names"
        yield ""
        yield "| Gap | Stories | Accepted | Acceptance rate | Flag share of labels |"
        yield "| --- | ---: | ---: | ---: | ---: |"
        for gap, totals in sorted(gaps.items()):
            flags = f"{totals['flags'] / totals['cases']:.1%}" if totals["cases"] else "none"
            yield (f"| {gap} | {totals['stories']} | {totals['accepted']} | "
                   f"{totals['accepted'] / totals['stories']:.1%} | {flags} |")
    if pictures:
        yield ""
        yield "## Pending pictures"
        yield ""
        yield "Slots a later image stage fills. Kind shares, sources and realism defects of the distinct pictures."
        yield ""
        for title, values in (("Kind", Counter(slot["kind"] for slot in pictures.values())),
                              ("Source", Counter(slot["source"] for slot in pictures.values())),
                              ("Defect", Counter(name for slot in pictures.values() for name in slot.get("look", ())))):
            total = sum(values.values())
            yield f"- {title}: " + ", ".join(f"{name} {count} ({count / total:.0%})" for name, count in sorted(values.items()))
    if rules:
        yield ""
        yield "## Acceptance by rule"
        yield ""
        yield "| Rule | Stories | Accepted | dropped_disputed | Acceptance rate |"
        yield "| --- | ---: | ---: | ---: | ---: |"
        for rule, totals in sorted(rules.items()):
            accepted, stories = totals["accepted"], totals["stories"]
            yield f"| {rule} | {stories} | {accepted} | {totals['dropped_disputed']} | {accepted / stories:.1%} |"
    if mechanisms:
        yield ""
        yield "## Acceptance by mechanism"
        yield ""
        yield "| Mechanism | Stories | Accepted | Acceptance rate |"
        yield "| --- | ---: | ---: | ---: |"
        for mechanism, totals in sorted(mechanisms.items()):
            accepted, stories = totals["accepted"], totals["stories"]
            yield f"| {mechanism} | {stories} | {accepted} | {accepted / stories:.1%} |"
    yield ""
    yield "## Anchor length"
    yield ""
    yield "| Bucket | Families | Failures | Assessments |"
    yield "| --- | ---: | ---: | ---: |"
    for name, length in lengths.items():
        yield f"| {name} | {length['families']} | {length['failures']} | {length['cases']} |"
    yield ""
    yield "## Name-gender balance in flagged chats"
    yield ""
    for role, balance in name_balance(labeled_cases).items():
        yield f"- {role}: {json.dumps(balance, sort_keys=True)}"
    counts["attempt failure reasons"] = reasons
    for name, counter in counts.items():
        yield ""
        yield f"## {name.title()}"
        yield ""
        for key, count in sorted(counter.items()):
            yield f"- {key}: {count}"
        if not counter:
            yield "No entries."

    if failed_attempts:
        yield ""
        yield "## Failed attempts by story"
        yield ""
        yield "| Family | Stage | Reason | Attempts |"
        yield "| --- | --- | --- | ---: |"
        for family, failure, count in failed_attempts:
            stage, separator, reason = failure.partition(": ")
            if not separator:
                stage, reason = "Unknown", failure
            yield "| " + " | ".join(value.replace("|", r"\|")
                                    for value in (family, stage, reason, str(count))) + " |"


def quality_artifacts(output, accepted):
    from audit import write_audit
    from offline import case_labels
    from view_pilot import render

    (output / "stories.md").write_text("\n".join(render(accepted)) + "\n", encoding="utf-8")
    cases = [label for record in accepted for case in record["cases"] for label in case_labels(case)]
    if cases:
        write_audit(cases, output / "audit", 314, count=min(100, len(cases)))

    yield "## Model usage by stage"
    database = output / "batch_state.sqlite"
    rows = []
    if database.is_file():
        with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='stage_usage'").fetchone():
                rows = db.execute("SELECT * FROM stage_usage ORDER BY model, stage").fetchall()
    if rows:
        yield ""
        yield "| Model | Stage | Requests | Request seconds | Prompt tokens | Completion tokens |"
        yield "| --- | --- | ---: | ---: | ---: |"
        for model, stage, requests, seconds, prompt, completion in rows:
            yield f"| {model} | {stage} | {requests} | {seconds:.2f} | {prompt} | {completion} |"
        yield ""
        yield "Request durations include retries and can overlap. Token counts come from returned usage."
    else:
        yield ""
        yield "No checkpointed request usage."

    wall = output / "pilot_seconds"
    elapsed = sum(map(int, wall.read_text().splitlines())) if wall.exists() else 0
    yield ""
    if elapsed and accepted:
        yield f"- Pilot wall time: {elapsed} seconds for {len(accepted)} finished stories"
        for count in (500, 2500):
            yield f"- Projected hours for {count:,} stories: {elapsed * count / len(accepted) / 3600:.2f}"
    else:
        yield "- Wall-time projections require elapsed time and finished stories."


def writer_note_report(records):
    hits = defaultdict(set)
    rejected = set()
    for record in records:
        fid = record["family_id"]
        for case, turn, _ in family_notes(record):
            hits[fid].add((case, turn))
        if (record.get("failure") == "WriterNoteLeak" or
                any("Writer note in " in str(value) for value in record.get("failure_reasons", {}))):
            rejected.add(fid)
    yield "## Writer-note leaks"
    yield ""
    yield f"- Families with writer-note hits: {len(hits.keys() | rejected)}"
    for fid in sorted(hits.keys() | rejected):
        details = ", ".join(f"{case.removeprefix(fid + '-')}/{turn}" for case, turn in sorted(hits[fid]))
        yield f"- {fid} ({details or 'generation check'})"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot_output", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--allow-partial", action="store_true",
                        help="Ignore an incomplete final checkpoint after an interrupted run")
    parser.add_argument("--real", type=Path, action="append", default=[],
                        help="Existing real-source case JSONL for the realism comparison")
    parser.add_argument("--discord-parquet", type=Path, help="Pinned Discord-Dialogues parquet for aggregate style metrics")
    parser.add_argument("--exported", type=Path, help="Use an existing exported JSONL for the shortcut check")
    parser.add_argument("--word-diagnostics", action="store_true", help="Summarize the whole-chat shortcut model")
    parser.add_argument("--quality-run", action="store_true", help="Write stories.md, audit and model usage")
    args = parser.parse_args()
    records = list(load_jsonl(args.pilot_output, allow_partial=args.allow_partial))
    if args.quality_run:
        records = list({record["family_id"]: record for record in records}.values())
    accepted = [record for record in records if safe_family(record) and record.get("cases")]
    grounding, exportable = grounding_report(accepted)
    if args.exported:
        exported = load_jsonl(args.exported)
    else:
        splits = assign_splits((case for record in accepted for case in record["cases"]), 0)
        exported = checked_rows(exportable, splits)
    imported = args.pilot_output.with_name("real_reviewed.jsonl")
    if imported.is_file():
        exported = chain(exported, (row for case in load_jsonl(imported)
                                    if safe_family(case) and case["teacher_review"]["disposition"] == "accept"
                                    for row in export(case)))
    archived_counts = {case["id"]: len(case["expected"]["evidence_turns"])
                       for family in exportable for original in family["cases"]
                       for case in case_labels(original) if "evidence_turns" in case["expected"]}
    rows = list(shortcut_rows(exported, archived_counts=archived_counts))
    shortcut = ["## Shortcut checks", "", *shortcut_report(rows, prepared=True)]
    if args.word_diagnostics:
        shortcut.extend(["", "## Whole-chat word diagnostics", "", *(f"- {line}" for line in word_diagnostics(rows))])
    paths = args.real or ([args.pilot_output.with_name("real_input.jsonl")]
                          if not imported.is_file() and args.pilot_output.with_name("real_input.jsonl").is_file() else [])
    reference = discord_turn_reference(args.discord_parquet) if args.discord_parquet else ()
    real_cases = chain.from_iterable(load_jsonl(path) for path in paths)
    realism = ["## Synthetic vs. real", "", *(
        f"- {line}" for line in realism_report(rows, real_cases, chat_reference=reference))]
    leaks = list(writer_note_report(records))
    usage = list(quality_artifacts(args.report.parent.resolve(), accepted)) if args.quality_run else []
    args.report.write_text("\n".join([*report(records), "", *grounding, "", *position_report(exportable), "", *surface_report(accepted), "",
                                      *flip_report(exportable), "", *leaks, "", *shortcut, "", *realism, "", *usage]) + "\n", encoding="utf-8")
    print("\n".join(shortcut))


if __name__ == "__main__":
    main()
