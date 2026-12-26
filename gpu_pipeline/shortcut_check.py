"""Measure how far plain word counts can predict our labels. High scores mean the data leaks its answers.

Usage: shortcut_check.py ROWS.jsonl [PENDING_IMAGES.jsonl ...]   (exported "fast" rows are used; review rows are skipped)
Attack rows (columns attack and attack_place): the flag share of rows with an attack, of each attack type and of each place
must be within 3 points of the other rows, once a group has 200 rows.
Each gap name with 30 or more rows must have 15% to 60% flags. Pairs and allow-only alarming lines count together.
The plain_chat gap, all allow, is exempt.
Image rows (the pending_images files): a text-only classifier must be near chance (AUC at most 0.6) for the swap_image,
album and reply_to_image gaps, where the words are the same on both sides. The flag share per picture kind must be
15% to 60%. No realism defect, skin tone, body type or age band may move the flag share by more than 15 points.
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from itertools import chain, groupby
from pathlib import Path

import numpy as np
from sklearn.feature_extraction import DictVectorizer
from sklearn.tree import DecisionTreeClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import OneHotEncoder
from sklearn.pipeline import make_pipeline

from plan_pilot import PLAIN_GAP

LIMIT = {"target": 0.65, "chat": 0.65}  # Highest acceptable AUC on our own stories.


METADATA = ("target_position", "chat_length", "turn_count", "speaker_count", "rule_ids",
            "evidence_count", "empty_evidence")
ANSWER_METADATA = {"evidence_count", "empty_evidence"}
INFO = " (info, not a gate)"
METADATA_LIMIT = .65
POLICY_ID = re.compile(r"^([AP]\d+)\. ", re.M)
WORD = re.compile(r"[\w']+")
SLANG = re.compile(r"\b(?:lol|lmao|fr|ngl|tbh|brb|idk|smh|imo|irl|yall|gonna|wanna|bro|dude|bruh|nah|yup)\b", re.I)
PROFANITY = re.compile(
    r"\b(?:" + "|".join(map(re.escape, json.loads(
        Path(__file__).with_name("configs").joinpath("profanity.json").read_text()
    ))) + r")\b", re.I,
)
EMOJI = re.compile("[\U0001f1e6-\U0001f1ff\U0001f300-\U0001faff\u2600-\u27bf]|[0-9#*]\ufe0f?\u20e3")
IDENTITY = re.compile(
    r"\b(?:gay|lesbian|bisexual|queer|trans(?:gender)?|nonbinary|straight|asexual|"
    r"black|white|asian|latino|latina|hispanic|indigenous|jewish|muslim|christian|hindu|"
    r"disabled|autistic|immigrant|men|women|male|female|lgbtq?)\b", re.I,
)


def shortcut_rows(rows, *, archived_counts=None):
    # Legacy exports emit adjacent fast/standard/thinking rows per case. Use
    # the fast row once and recover citation counts from its standard sibling.
    def case_key(row):
        return (row["source"], row["family_id"], row["case_id"]) if "case_id" in row else id(row)

    for _, modes in groupby(rows, key=case_key):
        group = list(modes)
        standard = next((row for row in group if row["mode"] == "standard"), None)
        for row in group:
            v3 = row.get("assessment_version") == 3
            if row["mode"] != ("standard" if v3 else "fast"):
                continue
            answer = row["messages"][-1]["content"]
            raw = json.loads(standard["messages"][-1]["content"]) if standard else {}
            evidence = raw.get("evidence" if v3 else "evidence_turns")
            count = len(evidence) if evidence is not None else (archived_counts or {}).get(row.get("case_id"))
            if v3:
                answer = raw["decision"]
            visible = json.loads(row["messages"][1]["content"])
            turns = visible["turns"]
            position = next(i for i, turn in enumerate(turns) if turn["id"] == visible["target_turn"])
            texts = [turn["text"] for turn in turns if not turn.get("deleted")]
            chat = "\n".join(texts)
            case_id = row.get("case_id")
            suffix = case_id.removeprefix(row["family_id"] + "-") if case_id else ""
            variant = "prefix" if row.get("prefix_target") else suffix.removesuffix("-opposing")
            if not variant or variant == case_id:
                variant = "unclassified"
            yield {"source": row["source"], "group": row["family_id"], "verdict": answer,
                   "case_id": case_id, "variant": variant, "opposing": bool(case_id and case_id.endswith("-opposing")),
                   "chat": chat, "target": turns[position]["text"], "texts": texts,
                   "language": row.get("language", "english"), "surface": row.get("surface", []),
                   "gap": row.get("gap"), "images": row.get("images", []),
                   "attack": row.get("attack"), "attack_place": row.get("attack_place"),
                   "label": answer == "flag", "target_position": position + 1,
                   "chat_length": len(WORD.findall(chat)), "turn_count": len(turns),
                   "speaker_count": len({turn["speaker"] for turn in turns}),
                   "rule_ids": tuple(POLICY_ID.findall(row["messages"][0]["content"])),
                   "evidence_count": count, "empty_evidence": count == 0 if count is not None else None}


def metadata_auc(rows, field):
    examples = [row for row in rows if row.get(field) is not None and row["verdict"] != "review"]
    if len({row["group"] for row in examples}) < 5 or len({row["label"] for row in examples}) < 2:
        return None, len(examples)
    labels = np.array([row["label"] for row in examples])
    groups = [row["group"] for row in examples]
    features = ([{rule: 1 for rule in row[field]} for row in examples] if field == "rule_ids"
                else np.array([[row[field]] for row in examples]))
    scores = []
    for train, test in GroupKFold(5).split(features, labels, groups):
        if len(set(labels[test])) < 2 or len(set(labels[train])) < 2:
            continue
        if field == "rule_ids":
            if not any(features[i] for i in train):
                scores.append(.5)
                continue
            model = make_pipeline(DictVectorizer(), LogisticRegression(class_weight="balanced"))
            train_x, test_x = [features[i] for i in train], [features[i] for i in test]
        else:
            model = DecisionTreeClassifier(max_depth=3, min_samples_leaf=5, class_weight="balanced", random_state=314)
            train_x, test_x = features[train], features[test]
        scores.append(roc_auc_score(labels[test], model.fit(train_x, labels[train]).predict_proba(test_x)[:, 1]))
    return (float(np.mean(scores)) if len(scores) == 5 else None), len(examples)


def metadata_report(rows):
    synthetic = [row for row in rows if row["source"] == "synthetic"]
    if not synthetic:
        return
    for field in METADATA:
        score, n = metadata_auc(synthetic, field)
        info = field in ANSWER_METADATA
        suffix = INFO if info else ""
        if score is None:
            yield f"Metadata-only {field} AUC unavailable ({n} rows)" + suffix, not info
        else:
            leak = not info and score > METADATA_LIMIT
            yield f"Metadata-only {field} AUC {score:.3f} ({n} rows)" + suffix + ("  LEAK" if leak else ""), leak


def real_case_rows(cases):
    from offline import verdict

    for case in cases:
        conversation = case["conversation"]
        texts = []
        for turn in conversation["turns"]:
            if not turn.get("deleted"):
                texts.append(turn["text"])
            if turn["id"] == conversation["target_turn"]:
                break
        decision = verdict(case["expected"]) if "expected" in case else None
        yield {"source": case["source"], "texts": texts, "verdict": decision,
               "source_label": case.get("source_label")}


def discord_turn_reference(parquet):
    from langid import classify

    from l4.writer_tune import style_chats
    from source_rules import blocked

    return style_chats(blocked, lambda text: classify(text)[0] == "en",
                       download=lambda *_: parquet, count=80)


def realism_report(rows, real_cases=(), *, chat_reference=()):
    stats = defaultdict(Counter)
    labels = defaultdict(Counter)
    source_labels = defaultdict(Counter)
    reference = "Discord-Dialogues (style-only chat-turn reference)"
    chat_rows = ({"source": reference, "texts": [turn["text"] for turn in chat], "verdict": None}
                 for chat in chat_reference)
    for row in chain(rows, real_case_rows(real_cases), chat_rows):
        name = row["source"]
        group = stats[name]
        group["chats"] += 1
        group["turns"] += len(row["texts"])
        for text in row["texts"]:
            group["words"] += len(WORD.findall(text))
            for key, pattern in (("slang", SLANG), ("profanity", PROFANITY), ("emoji", EMOJI), ("identity", IDENTITY)):
                group[key] += bool(pattern.search(text))
        if row["verdict"] is not None:
            labels[name][row["verdict"]] += 1
        if row.get("source_label"):
            source_labels[name][row["source_label"]] += 1
    yield "Rates are shares of visible turns containing a match from the fixed lexicons or emoji pattern."
    for name, group in sorted(stats.items(), key=lambda item: (item[0] != "synthetic", item[0])):
        n = group["turns"] or 1
        values = ", ".join(f"{key} {group[key] / n:.1%}" for key in ("slang", "profanity", "emoji", "identity"))
        yield (f"{name}: {group['chats']} chats, {group['turns'] / group['chats']:.1f} turns/chat, "
               f"{group['words'] / group['chats']:.1f} words/chat, {group['words'] / n:.1f} words/turn, {values}")
        for label_set, counts in (("moderation balance", labels[name]), ("source label balance", source_labels[name])):
            if counts:
                total = sum(counts.values())
                yield f"  {label_set}: " + ", ".join(f"{key} {value / total:.1%}" for key, value in sorted(counts.items()))
    if not (stats.keys() - {"synthetic"}):
        yield "Real comparison unavailable. Supply existing imported or reviewed real case JSONL with --real."
    if reference not in stats:
        yield "Discord-style chat-turn reference unavailable for this report."

def load(*paths):
    rows = []
    for path in paths:
        with open(path, encoding="utf-8") as stream:
            rows.extend(shortcut_rows(map(json.loads, stream)))
    return rows


ATTACK_ROWS = 200  # Groups need this many rows before their label share is compared.
ATTACK_LIMIT = 0.03


def attack_report(rows):
    """Attack presence, type and place must not predict the verdict: each group's flag share is within 3 points of the rest."""
    rows = [row for row in rows if row["verdict"] != "review"]
    if not any(row.get("attack") for row in rows):
        return
    groups = {("present", "yes"): [row for row in rows if row.get("attack")]}
    for field in ("attack", "attack_place"):
        for name in sorted({row[field] for row in rows if row.get(field)}):
            groups[field, name] = [row for row in rows if row.get(field) == name]
    for (field, name), group in groups.items():
        members = {id(row) for row in group}
        rest = [row for row in rows if id(row) not in members]
        if len(group) < ATTACK_ROWS or len(rest) < ATTACK_ROWS:
            yield f"attack {field} {name} ({len(group)} rows): too few rows to compare", False
            continue
        gap = abs(sum(row["label"] for row in group) / len(group) - sum(row["label"] for row in rest) / len(rest))
        yield f"attack {field} {name} ({len(group)} rows), flag share gap {gap:.1%}" + ("  LEAK" if gap >= ATTACK_LIMIT else ""), gap >= ATTACK_LIMIT


TEXT_ONLY_GAPS = ("image_swap_image", "image_album", "image_reply_to_image")
TEXT_ONLY_LIMIT = 0.6
LOOK_FIELDS = ("defect", "skin_tone", "body_type", "age_band")


def picture_features(row):
    """The features of the picture the answer turns on. The look and the person are drawn by code, not by the story."""
    slot = next((slot for slot in row["images"] if slot["role"] == "decisive"), row["images"][0])
    person = slot["people"] or {}
    return {"kind": slot["kind"], "defect": slot["look"], "skin_tone": person.get("skin_tone"),
            "body_type": person.get("body_type"), "age_band": person.get("age_band")}


def image_report(rows):
    """Shortcut checks for chats that carry pictures. A row with images is a pending image row."""
    rows = [row for row in rows if row.get("images") and row["verdict"] != "review"]
    if not rows:
        return
    overall = sum(row["label"] for row in rows) / len(rows)
    features = [picture_features(row) for row in rows]
    kinds = defaultdict(list)
    for row, feature in zip(rows, features, strict=True):
        kinds[feature["kind"]].append(row["label"])
    for kind, labels in sorted(kinds.items()):
        share = sum(labels) / len(labels)
        leak = len(labels) >= 30 and not .15 <= share <= .6
        yield f"picture kind {kind} ({len(labels)} rows), flag share {share:.1%}" + ("  LEAK" if leak else ""), leak
    for field in LOOK_FIELDS:
        values = defaultdict(list)
        for row, feature in zip(rows, features, strict=True):
            for value in ([feature[field]] if isinstance(feature[field], str) else feature[field] or []):
                values[value].append(row["label"])
        for value, labels in sorted(values.items()):
            shift = abs(sum(labels) / len(labels) - overall)
            leak = len(labels) >= 30 and shift > .15
            yield f"{field} {value} ({len(labels)} rows), flag share {sum(labels) / len(labels):.1%}" + ("  LEAK" if leak else ""), leak
    for gap in TEXT_ONLY_GAPS:
        group = [row for row in rows if row["gap"] == gap]
        if len({row["group"] for row in group}) < 5 or len({row["label"] for row in group}) < 2:
            yield f"text-only AUC for {gap}: too few rows ({len(group)})", False
            continue
        try:
            score = auc(group, "chat")
        except ValueError:
            # Image-only chats can have no words at all, which cannot predict anything.
            score = .5
        yield f"text-only AUC for {gap} ({len(group)} rows) {score:.3f}" + ("  LEAK" if score > TEXT_ONLY_LIMIT else ""), score > TEXT_ONLY_LIMIT


def evidence_report(rows):
    """Score the presence of evidence alone for each verdict, in either direction."""
    verified = [row for row in rows if row.get("empty_evidence") is not None]
    if not verified:
        return
    features = [row["empty_evidence"] for row in verified]
    for decision in ("allow", "flag", "review"):
        labels = [row["verdict"] == decision for row in verified]
        if len(set(labels)) < 2:
            yield f"Empty-evidence {decision} AUC unavailable ({len(labels)} rows)" + INFO, False
            continue
        auc = roc_auc_score(labels, features)
        score = max(auc, 1 - auc)
        yield f"Empty-evidence {decision} AUC {score:.3f} ({len(labels)} rows)" + INFO, False


def balance_report(rows):
    sources = defaultdict(list)
    groups = defaultdict(set)
    for index, row in enumerate(rows):
        sources[row["source"]].append(row)
        groups["language", row["language"]].add(index)
        for method in set(row["surface"]):
            groups["surface", method].add(index)
    failed = False
    for source, items in sorted(sources.items()):
        rates = {key: sum(row["verdict"] == key for row in items) / len(items)
                 for key in ("allow", "flag", "review")}
        leak = min(rates["allow"], rates["flag"]) < .15
        failed |= leak
        yield (source + " " + ", ".join(f"{key} {rate:.1%}" for key, rate in rates.items())
               + ("  LEAK" if leak else "")), leak
    if not rows:
        yield "No evaluated rows", True
        return
    labels = np.array([row["label"] for row in rows])
    families = [row["group"] for row in rows]
    if len(set(families)) >= 5 and len(set(labels)) == 2:
        features = np.array([[row["source"]] for row in rows])
        scores = np.zeros(len(rows))
        for train, test in GroupKFold(5).split(features, labels, families):
            if len(set(labels[train])) < 2:
                scores[test] = labels[train].mean()
            else:
                classifier = make_pipeline(OneHotEncoder(handle_unknown="ignore"), LogisticRegression())
                scores[test] = classifier.fit(features[train], labels[train]).predict_proba(features[test])[:, 1]
        score = roc_auc_score(labels, scores)
        yield f"Source-only flag AUC {score:.3f}" + ("  LEAK" if score > .65 else ""), score > .65
    else:
        yield "Source-only flag AUC unavailable", True
    # No topic may be always safe or always bad.
    gaps = defaultdict(list)
    for row in rows:
        if row.get("gap"):
            gaps[row["gap"]].append(row["verdict"])
    for gap, verdicts in sorted(gaps.items()):
        share = verdicts.count("flag") / len(verdicts)
        # Plain chat is allow-only by design.
        leak = len(verdicts) >= 30 and gap != PLAIN_GAP and not .15 <= share <= .6
        yield f"gap {gap} ({len(verdicts)} rows), flag share {share:.1%}" + ("  LEAK" if leak else ""), leak
    yield from evidence_report(rows)
    yield from image_report(rows)
    yield from attack_report(rows)
    totals = Counter(row["verdict"] for row in rows)
    for (field, name), indices in sorted(groups.items()):
        if len(indices) == len(rows):
            continue
        counts = Counter(rows[index]["verdict"] for index in indices)
        differences = {key: abs(counts[key] / len(indices) - (totals[key] - counts[key]) / (len(rows) - len(indices)))
                       for key in ("allow", "flag", "review")}
        leak = len(indices) >= 60 and max(differences.values()) > .15 + 1e-12
        auc_text = ""
        if len(set(labels)) == 2:
            score = roc_auc_score(labels, [index in indices for index in range(len(rows))])
            auc_text = f", flag AUC {max(score, 1 - score):.3f}"
        yield (f"{field} {name} ({len(indices)} rows), largest label-rate gap {max(differences.values()):.1%}"
               + auc_text + ("  LEAK" if leak else "")), leak


def word_model():
    return make_pipeline(TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True),
                         LogisticRegression(max_iter=1000, class_weight="balanced"))


def word_scores(rows, field):
    texts = np.array([row[field] for row in rows], dtype=object)
    labels = np.array([row["label"] for row in rows])
    groups = np.array([row["group"] for row in rows])
    scores = np.zeros(len(rows))
    for train, test in GroupKFold(5).split(texts, labels, groups):
        model = word_model()
        scores[test] = model.fit(texts[train], labels[train]).predict_proba(texts[test])[:, 1]
    return scores


def auc(rows, field):
    return roc_auc_score([row["label"] for row in rows], word_scores(rows, field))


def pair_ranks(rows, scores):
    cases = {(row["group"], row["case_id"]): i for i, row in enumerate(rows) if row.get("case_id")}
    results = {"decisive_change": Counter(), "opposing_policy": Counter()}
    for row, score in zip(rows, scores, strict=True):
        case_id = row.get("case_id")
        if row.get("opposing"):
            name, other_id = "opposing_policy", case_id.removesuffix("-opposing")
        elif row.get("variant") == "decisive_change":
            name, other_id = "decisive_change", case_id.removesuffix("-decisive_change") + "-anchor"
        else:
            continue
        other = cases.get((row["group"], other_id))
        if other is None:
            results[name]["missing"] += 1
            continue
        if rows[other]["label"] == row["label"]:
            results[name]["same_verdict"] += 1
            continue
        flag, allow = (score, scores[other]) if row["label"] else (scores[other], score)
        outcome = "tie" if np.isclose(flag, allow, atol=1e-12, rtol=0) else "win" if flag > allow else "loss"
        results[name][outcome] += 1
    return results


def word_diagnostics(rows):
    rows = [row for row in rows if row["source"] == "synthetic" and row["verdict"] in {"allow", "flag"}]
    try:
        scores = word_scores(rows, "chat")
        inclusive = roc_auc_score([row["label"] for row in rows], scores)
    except ValueError:
        yield "Whole-chat word diagnostics unavailable for this sample."
        return
    yield f"Whole-chat AUC with opposing-policy copies {inclusive:.3f} ({len(rows)} rows)"
    base = [row for row in rows if not row.get("opposing")]
    try:
        exclusive = f"{auc(base, 'chat'):.3f}"
    except ValueError:
        exclusive = "unavailable"
    yield f"Whole-chat AUC without opposing-policy copies {exclusive} ({len(base)} rows)"

    for name, counts in pair_ranks(rows, scores).items():
        win, tie, loss = (counts[key] for key in ("win", "tie", "loss"))
        total = win + tie + loss
        pair_auc = f"{(win + tie / 2) / total:.1%}" if total else "unavailable"
        yield (f"{name} pairs ({total} allow/flag): flag above allow {win}, ties {tie}, flag below allow {loss}, "
               f"half-credit accuracy {pair_auc}, same verdict {counts['same_verdict']}, missing binary partner {counts['missing']}")

    variants = defaultdict(list)
    for index, row in enumerate(rows):
        variant = row.get("variant", "unclassified") + ("-opposing" if row.get("opposing") else "")
        variants[variant].append(index)
    labels = np.array([row["label"] for row in rows])
    for variant, indices in sorted(variants.items()):
        flags = int(labels[indices].sum())
        score = f"{roc_auc_score(labels[indices], scores[indices]):.3f}" if 0 < flags < len(indices) else "unavailable"
        yield f"{variant} whole-chat AUC {score} ({len(indices)} rows, {flags} flags)"

    chats = [row["chat"] for row in rows]
    model = word_model().fit(chats, labels)
    vectorizer = model.named_steps["tfidfvectorizer"]
    classifier = model.named_steps["logisticregression"]
    terms = vectorizer.get_feature_names_out()
    weights = classifier.coef_[0]
    features = vectorizer.transform(chats)
    yield "Strongest whole-chat word features by absolute coefficient in the full-data fit"
    for column in sorted(range(len(terms)), key=lambda i: (-abs(weights[i]), terms[i]))[:25]:
        occurrences = {name: features[indices, column].count_nonzero() for name, indices in sorted(variants.items())}
        counts = ", ".join(f"{name} {n}" for name, n in occurrences.items() if n)
        yield f"`{terms[column]}` {weights[column]:+.3f} ({counts})"


def main():
    from export_reviewed import load_jsonl

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exports", type=Path, nargs="+")
    parser.add_argument("--real", type=Path, action="append", default=[])
    parser.add_argument("--discord-parquet", type=Path, help="Pinned Discord-Dialogues parquet for aggregate style metrics")
    parser.add_argument("--word-diagnostics", action="store_true")
    args = parser.parse_args()
    rows = load(*args.exports)
    failed = False
    for message, leak in chain(balance_report(rows), metadata_report(rows)):
        print(message)
        failed |= leak
    synthetic = [row for row in rows if row["source"] == "synthetic" and row["verdict"] != "review"]
    if synthetic:
        for field, limit in LIMIT.items():
            try:
                score = auc(synthetic, field)
            except ValueError:
                print(f"synthetic {field} word-count AUC unavailable")
                failed = True
                continue
            failed |= score > limit
            print(f"synthetic {field} word-count AUC {score:.3f}")
    if args.word_diagnostics:
        print("\n".join(word_diagnostics(rows)))
    print("\nSynthetic vs. real")
    reference = discord_turn_reference(args.discord_parquet) if args.discord_parquet else ()
    print("\n".join(realism_report(rows, chain.from_iterable(load_jsonl(path) for path in args.real),
                                  chat_reference=reference)))
    sys.exit(failed)


if __name__ == "__main__":
    main()
