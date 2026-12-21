"""Print design statistics of pilot runs: acceptance per rule, chat shape, and how well bag-of-words
models predict the label on unseen situations from parts of the chat that should not decide it.

    python audit_design.py RUN_DIR [RUN_DIR ...]   (each folder holds families.jsonl)
"""

import collections
import json
import re
import sys
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold

CONFIG = Path(__file__).resolve().parent / "configs"
WARN = 0.65
# Words that mark a message as sexual, romantic or heated, to check that the background is not always bland.
SPICY = re.compile(r"\b(sex\w*|nude\w*|naked|horny|boob\w*|dick|ass|porn\w*|fuck\w*|hook\w* up|kiss\w*|dating|date|flirt\w*|"
                   r"crush\w*|bitch|shit|damn|hot|cute|gorgeous|idiot\w*|stupid|trash|hate|sucks?)\b", re.I)
EMOJI_ONLY = re.compile(r"^[^\w\s]+$")


def rule_of_mechanism():
    """Map every situation id found in the config files to its rule."""
    rules = {}

    def walk(node):
        if isinstance(node, dict):
            if "id" in node and "rule" in node:
                rules[node["id"]] = node["rule"]
            node = list(node.values())
        if isinstance(node, list):
            for child in node:
                walk(child)

    for path in CONFIG.glob("*.json"):
        walk(json.loads(path.read_text(encoding="utf-8")))
    return rules


def load(folders):
    """Yield every family record, accepted or failed."""
    for folder in folders:
        for line in Path(folder, "families.jsonl").read_text(encoding="utf-8").splitlines():
            yield json.loads(line)


def changed_turns(chat, other):
    """Indexes of turns of chat that are not in other (compared by speaker and text)."""
    seen = collections.Counter((t["speaker"], t["text"]) for t in other["turns"])
    changed = []
    for index, turn in enumerate(chat["turns"]):
        key = (turn["speaker"], turn["text"])
        if seen[key]:
            seen[key] -= 1
        else:
            changed.append(index)
    return changed


def distance(cases):
    """Messages between the last deciding line and the last message, from the anchor and decisive_change chats."""
    if "anchor" not in cases or "decisive_change" not in cases:
        return None
    gaps = []
    for name, other in (("anchor", "decisive_change"), ("decisive_change", "anchor")):
        chat = cases[name]["conversation"]
        changed = [i for i in changed_turns(chat, cases[other]["conversation"]) if i < len(chat["turns"]) - 1]
        if changed:
            gaps.append(len(chat["turns"]) - 2 - max(changed))
    return min(gaps) if gaps else None


def logistic():
    """Regularization 1/4. Newer scikit-learn calls the strength alpha and deprecates C."""
    try:
        return LogisticRegression(alpha=0.25, class_weight="balanced", max_iter=2000)
    except TypeError:
        return LogisticRegression(C=4, class_weight="balanced", max_iter=2000)


def auc_by_situation(texts, y, groups):
    """Cross-validated AUC of a bag-of-words model, never trained on the situation it is tested on."""
    folds = min(5, len(set(groups)))
    if folds < 2 or len(set(y)) < 2:
        return None
    score = np.zeros(len(y))
    try:
        for train, test in GroupKFold(n_splits=folds).split(texts, y, groups):
            if len(set(y[train])) < 2:
                return None
            vectors = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
            model = logistic()
            model.fit(vectors.fit_transform([texts[i] for i in train]), y[train])
            score[test] = model.predict_proba(vectors.transform([texts[i] for i in test]))[:, 1]
    except ValueError:
        return None
    return roc_auc_score(y, score)


def show(name, value, *, either_way=False):
    """Print an AUC and warn when it is above the limit (or below 1 - limit for features with no learned sign)."""
    if value is None:
        print(f"  {name}: not enough data")
        return []
    high = max(value, 1 - value) if either_way else value
    print(f"  {name}: {value:.3f}" + (f"   WARNING above {WARN}" if high > WARN else ""))
    return [name] if high > WARN else []


def main(folders):
    rule = rule_of_mechanism()
    accepted = collections.defaultdict(lambda: [0, 0])
    speakers, words, behaviour, stances = collections.Counter(), [], collections.Counter(), collections.Counter()
    moods, gaps = collections.Counter(), collections.Counter()
    last_link = collections.Counter()
    background_links = background_spicy = background_total = 0
    versions = collections.Counter()
    rows = []
    for family in load(folders):
        name = rule.get(family.get("mechanism_id"), family.get("story_kind", "unknown"))
        accepted[name][1] += 1
        if "failure" in family:
            continue
        accepted[name][0] += 1
        cases = family["cases"]
        cases = {c["id"].rsplit("-", 1)[-1]: c for c in (cases.values() if isinstance(cases, dict) else cases)}
        versions[len(cases)] += 1
        first = next(iter(cases.values()))
        chat = first["conversation"]
        turns = chat["turns"]
        speakers[len({t["speaker"] for t in turns})] += 1
        words += [len(t["text"].split()) for t in turns]
        own = [r for number, r in chat["policy"]["rules"].items() if not number.startswith("A")]
        kinds = [r for r in own if not r["key"].startswith("unrelated_")]
        behaviour[len(kinds)] += 1
        stances.update(r["stance"] for r in kinds)
        design = family.get("background") or {}
        mood = design.get("mood") or family.get("mood") or (family.get("plan") or {}).get("mood") or chat.get("mood")
        moods[mood or "not recorded"] += 1
        gap = design["distance"] if "distance" in design else distance(cases)
        if gap is not None:
            gaps[gap > 0] += 1
            last_link[gap > 0, bool(turns[-1].get("reply_to"))] += 1
        shared = turns[:-1] if "before" not in design else [*turns[:design["before"]],
                                                           *(turns[-1-gap:-1] if gap else [])]
        for turn in shared:
            background_total += 1
            background_links += bool(turn.get("reply_to"))
            background_spicy += bool(SPICY.search(turn["text"]))
        group = family.get("mechanism_id") or family["family_id"]
        for case in cases.values():
            violation = case["expected"]["violation"]
            if violation is None:
                continue
            t = case["conversation"]["turns"]
            texts = [x["text"] for x in t]
            rows.append(dict(group=group, y=int(violation), full=" ".join(texts), last3=" ".join(texts[-3:]),
                             last=texts[-1], history=" ".join(texts[:-1]), rules=case["conversation"]["policy"]["rendered"],
                             turns=len(t), words=sum(map(len, map(str.split, texts))), reply=int(bool(t[-1].get("reply_to")))))
    total = sum(versions.values())
    print(f"runs: {', '.join(map(str, folders))}")
    print(f"accepted families: {total} (versions per family {dict(versions)})")
    print("acceptance per rule:", {k: f"{a}/{b}" for k, (a, b) in sorted(accepted.items())})
    print("speakers per chat:", dict(sorted(speakers.items())))
    if words:
        quant = np.percentile(words, [10, 50, 90, 99])
        print(f"words per message p10/50/90/99: {quant.tolist()}, max {max(words)}; "
              f"{sum(20 <= w <= 60 for w in words) / len(words):.1%} have 20 to 60 words, "
              f"{sum(w <= 1 for w in words) / len(words):.1%} one word or less")
    print("mood of the background:", dict(moods))
    print(f"background messages with a sexual, romantic or heated word: {background_spicy} of {background_total}")
    print("behaviour rules per chat (not always-on, not unrelated):", dict(sorted(behaviour.items())),
          "stances", dict(stances))
    pairs = sum(gaps.values())
    print(f"distance: {gaps[True]} of {pairs} chats have background messages between the deciding lines and the last message")
    print(f"reply links: last message links in {last_link[True, True]} of {gaps[True]} chats with distance, "
          f"{last_link[False, True]} of {gaps[False]} adjacent chats; {background_links} of {background_total} background messages")
    y = np.array([r["y"] for r in rows])
    groups = np.array([r["group"] for r in rows])
    print(f"label rows {len(y)}, flag share {y.mean():.2f}" if len(y) else "no labelled rows")
    if not len(y):
        return
    print("AUC on unseen situations (bag of words):")
    warned = []
    for name, field in (("full chat", "full"), ("last 3 messages", "last3"), ("last message only", "last"),
                        ("history only", "history"), ("rules only", "rules")):
        warned += show(name, auc_by_situation([r[field] for r in rows], y, groups))
    for name, field in (("chat length in messages", "turns"), ("chat length in words", "words"), ("reply link on last message", "reply")):
        values = [r[field] for r in rows]
        warned += show(name, roc_auc_score(y, values) if len(set(values)) > 1 and len(set(y)) > 1 else None, either_way=True)
    print("warnings:", warned or "none")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
