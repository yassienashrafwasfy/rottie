"""Validate fixed key messages and score label leakage with held-out mechanisms."""

import argparse
from difflib import SequenceMatcher
from itertools import combinations
import json
from pathlib import Path
import re
import warnings

from counterfactual import NAME_CATEGORY
from plan_pilot import CONFIG, MECHANISMS


ROLES = {"S", "R", "O"}
SIDES = ("harmless", "harmful")
PLACEHOLDER = re.compile(r"\{[SRO]\}")
NAME_WORDS = (set(NAME_CATEGORY) | {"john", "jane", "mike", "sarah", "bob", "mary"}) - {
    "casey", "drew", "felix", "grace", "hugo", "iris", "jin", "jordan", "lily", "miles", "ruby",
}
WORD = re.compile(r"[\w]+(?:['’][\w]+)?", re.UNICODE)


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Repeated JSON field {key!r}")
        result[key] = value
    return result


def normalized(text):
    return " ".join(WORD.findall(PLACEHOLDER.sub("person", text).casefold())) or text.strip()


def text_errors(text, draft):
    if not isinstance(text, str) or not text.strip() or "\n" in text or "\r" in text:
        return ["expected a nonempty single-line message"]
    errors = []
    stripped = PLACEHOLDER.sub("", text)
    if "{" in stripped or "}" in stripped:
        errors.append("invalid name placeholder")
    if re.search(r"@\w|\b[A-Z][a-z]+\b", stripped) or NAME_WORDS.intersection(WORD.findall(stripped.casefold())):
        errors.append("possible literal name; use {S}, {R} or {O}")
    if draft and (stripped != stripped.lower() or not 2 <= len(WORD.findall(PLACEHOLDER.sub("person", text))) <= 14):
        errors.append("draft messages need 2–14 words and lowercase outside placeholders")
    return errors


def shape(item):
    if not isinstance(item, dict) or set(item) != {"id", "target", *SIDES} or not isinstance(item["id"], str):
        return False
    if not isinstance(item["target"], list) or not item["target"] or not all(isinstance(t, str) for t in item["target"]):
        return False
    return all(isinstance(item[side], list) and item[side] and
               all(isinstance(block, list) and block and
                   all(isinstance(turn, list) and len(turn) == 2 and all(isinstance(v, str) for v in turn)
                       for turn in block) for block in item[side]) for side in SIDES)


def validate(data, *, draft=False):
    errors, samples, signatures = [], [], []
    if (not isinstance(data, dict) or not {"version", "items"} <= data.keys()
            or set(data) - {"version", "items", "note", "unsuitable"}
            or type(data["version"]) is not int or data["version"] != 1 or not isinstance(data["items"], list)
            or ("note" in data and not isinstance(data["note"], str))):
        return ["expected version 1, an items array and optional note and unsuitable fields"], [], 0
    unsuitable = data.get("unsuitable", {})
    if (not isinstance(unsuitable, dict) or any(key not in MECHANISMS or not isinstance(reason, str)
                                               or not reason.strip() for key, reason in unsuitable.items())):
        errors.append("unsuitable must map mechanism IDs to reasons")
        unsuitable = {}
    used = set(unsuitable)
    for index, item in enumerate(data["items"], 1):
        if not shape(item):
            errors.append(f"item {index}: invalid fields, targets or blocks")
            continue
        key = item["id"]
        if key not in MECHANISMS or key in used:
            errors.append(f"{key}: unknown or duplicate mechanism")
        used.add(key)
        targets = item["target"]
        counts = [len(item[side]) for side in SIDES]
        if counts[0] != counts[1] or counts[0] < 2 or len(targets) < 2 or (draft and counts[0] != 4):
            errors.append(f"{key}: invalid counts, harmless/harmful/target = {counts[0]}/{counts[1]}/{len(targets)}")
        target_texts = {normalized(text) for text in targets}
        for number, text in enumerate(targets, 1):
            errors.extend(f"{key} target {number}: {error}" for error in text_errors(text, draft))
            signatures.append((key, f"target {number}", normalized(text)))
        for side in SIDES:
            for number, block in enumerate(item[side], 1):
                messages = [text for _, text in block]
                for turn, (role, text) in enumerate(block, 1):
                    location = f"{key} {side} {number} message {turn}"
                    if role not in ROLES:
                        errors.append(f"{location}: invalid role")
                    errors.extend(f"{location}: {error}" for error in text_errors(text, draft))
                    if normalized(text) in target_texts:
                        errors.append(f"{location}: repeats a target")
                signatures.append((key, f"{side} {number}", " / ".join(map(normalized, messages))))
                samples.append((key, side == "harmful", " ".join(PLACEHOLDER.sub(" ", text) for text in messages)))
        for number, (harmless, harmful) in enumerate(zip(item["harmless"], item["harmful"]), 1):
            if [role for role, _ in harmless] != [role for role, _ in harmful]:
                errors.append(f"{key} wording {number}: roles differ")
            lengths = [sum(len(WORD.findall(text)) for _, text in block) for block in (harmless, harmful)]
            if max(lengths) * 5 > min(lengths) * 8:
                warnings.warn(f"{key} wording {number}: length differs by more than 60% "
                              f"({lengths[0]} vs {lengths[1]} words)", stacklevel=2)

    duplicates = {}
    for (a, loc_a, text_a), (b, loc_b, text_b) in combinations(signatures, 2):
        if a == b or (a, b) in duplicates or not text_a or not text_b:
            continue
        shorter, longer = sorted((len(text_a), len(text_b)))
        if text_a == text_b or (shorter >= 12 and shorter >= 0.82 * longer
                                and SequenceMatcher(None, text_a, text_b, autojunk=False).ratio() >= 0.9):
            duplicates[a, b] = f"{a} {loc_a} ≈ {b} {loc_b}"
    errors.extend(f"cross-item near-duplicate: {match}" for match in duplicates.values())
    return errors, samples, len(unsuitable)


def classifier(samples):
    import numpy as np
    from sklearn.feature_extraction.text import CountVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import balanced_accuracy_score, roc_auc_score
    from sklearn.model_selection import GroupKFold

    if not samples:
        return ["Block classifier unavailable (no blocks)."]
    groups, labels, texts = map(np.asarray, zip(*samples, strict=True))
    folds = min(5, len(set(groups)))
    if folds < 2 or len(set(labels)) < 2:
        return ["Block classifier unavailable (requires at least two mechanisms and both labels)."]
    scores = np.zeros(len(labels))
    weights = []
    for train, test in GroupKFold(folds).split(texts, labels, groups):
        if len(set(labels[train])) < 2:
            return ["Block classifier unavailable (a training fold has one label)."]
        vectorizer = CountVectorizer(token_pattern=r"(?u)\b\w+(?:['’]\w+)?\b", binary=True)
        try:
            features = vectorizer.fit_transform(texts[train])
        except ValueError:
            return ["Block classifier unavailable (empty training vocabulary)."]
        model = LogisticRegression(max_iter=500, class_weight="balanced").fit(features, labels[train])
        scores[test] = model.predict_proba(vectorizer.transform(texts[test]))[:, 1]
        weights.append(dict(zip(vectorizer.get_feature_names_out(), model.coef_[0], strict=True)))
    words = {word for fold in weights for word in fold}
    ranked = sorted(words, key=lambda w: (sum(fold.get(w, 0) for fold in weights) / folds, w))
    hint = lambda tokens: ", ".join(f"{word} ({sum(f.get(word, 0) for f in weights) / folds:+.2f})" for word in tokens)
    return [f"Block classifier ({folds} mechanism-held-out folds, {len(groups)} blocks): "
            f"AUC {roc_auc_score(labels, scores):.3f}, balanced accuracy {balanced_accuracy_score(labels, scores >= .5):.3f}.",
            f"Allow words: {hint(ranked[:8])}.",
            f"Flag words: {hint(ranked[-8:][::-1])}."]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", type=Path, default=[CONFIG / "key_messages.json"])
    parser.add_argument("--draft", action="store_true", help="Require four blocks per side and apply draft text rules")
    args = parser.parse_args()
    status = 0
    for path in args.paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
        except (OSError, ValueError) as error:
            print(f"{path}: {error}")
            status = 1
            continue
        errors, samples, unsuitable = validate(data, draft=args.draft or "drafts" in path.parts)
        print(f"{path}: {len({key for key, _, _ in samples})} mechanisms, {unsuitable} unsuitable, {len(errors)} validation errors.")
        for error in errors:
            print(f"- {error}")
        print("\n".join(classifier(samples)))
        status |= bool(errors)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
