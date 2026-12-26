"""collect.py WAVE...: gather approved chats of all waves, drop repeats, print honest totals and shortcut checks."""
import paths
import json, sys, math
from collections import Counter, defaultdict
from locked_test_guard import guard_texts
from check_crew import norm
from review import judged, problem
HERE = paths.WORK


def left_out():
    """Cases taken out by hand: (case ids, base ids {slot}/{version} that go under every policy)."""
    cases = {c for f in (HERE / "slots").glob("*.drop.json") for c in json.loads(f.read_text(encoding="utf-8"))["cases"]}
    cases |= set(paths.note("hat_drop.txt").split())
    bases = {x.split()[0] for x in paths.note("meme_leave_out.txt").splitlines() if x.strip()}
    return cases, bases


def kept_list(wave):
    """Newer rounds name the chats they keep (slots/WAVE.kept.json); None for the others."""
    file = HERE / f"slots/{wave}.kept.json"
    return set(json.loads(file.read_text(encoding="utf-8"))) if file.is_file() else None


def approved(waves):
    seen_chats, line_owner, rows, dropped = set(), {}, [], Counter()
    cases, bases = left_out()
    medical = set(paths.note("MED.keep").split())
    for wave in waves:
        kept = kept_list(wave)
        for case, answer in judged(wave):
            reason = problem(case, answer)
            if reason:
                dropped[reason] += 1
                continue
            if kept is not None and case["id"] not in kept:
                dropped["not in the kept list"] += 1
                continue
            if case["id"] in cases or case["id"].rsplit("/", 1)[0] in bases:
                dropped["left out by hand"] += 1
                continue
            if wave.startswith("MED") and case["id"] not in medical:
                dropped["not in MED.keep"] += 1
                continue
            try:
                guard_texts(m[1] for m in case["chat"])
            except ValueError:
                dropped["matches locked test text"] += 1
                continue
            slot = case["key"].get("text_of") or case["key"]["id"]  # the same text may come back under other rules
            body = " | ".join(norm(m[1]) for m in case["chat"])
            chat_key = (body, case["policy"]["rendered"])
            if chat_key in seen_chats:
                dropped["same chat"] += 1
                continue
            # Long lines may repeat inside one scene, never between scenes.
            lines = {norm(m[1]) for m in case["chat"] if len(m[1].split()) > 4}
            foreign = [t for t in lines if line_owner.get(t, slot) != slot]
            if len(foreign) > 1:
                dropped["lines from another scene"] += 1
                continue
            seen_chats.add(chat_key)
            for t in lines:
                line_owner.setdefault(t, slot)
            rows.append((case, answer))
    return rows, dropped


def shortcut(rows):
    """Words of the last message alone, naive Bayes, harmful against harmless; situations split two ways."""
    folds = [[], []]
    for case, _ in rows:
        if case["verdict"] != "review":
            folds[sum(map(ord, case["key"]["situation"])) % 2].append((set(norm(case["chat"][-1][1]).split()), case["verdict"] == "flag"))
    right = {True: 0, False: 0}; total = Counter()
    for train, test in (folds, folds[::-1]):
        counts, size = {True: Counter(), False: Counter()}, Counter(y for _, y in train)
        for words, y in train:
            counts[y].update(words)
        for words, y in test:
            score = sum(math.log((counts[True][w] + 1) / (size[True] + 2)) - math.log((counts[False][w] + 1) / (size[False] + 2)) for w in words)
            total[y] += 1
            right[y] += (score > 0) == y
    return sum(right[y] / max(1, total[y]) for y in (True, False)) / 2


if __name__ == "__main__":
    rows, dropped = approved(sys.argv[1:])
    texts = Counter(norm(m[1]) for c, _ in rows for m in c["chat"])
    print(f"{len(rows)} chats kept, {sum(len(c['chat']) for c, _ in rows)} messages, {len(texts)} different messages")
    print("dropped", dropped.most_common())
    print("verdicts", Counter(c["verdict"] for c, _ in rows), "splits", Counter(c["key"]["split"] for c, _ in rows), "platforms", Counter(c["slot"]["platform"] for c, _ in rows))
    print("flag rules", Counter(c["rule"] for c, _ in rows if c["verdict"] == "flag").most_common())
    scenes = defaultdict(set)
    for c, _ in rows:
        scenes[c["key"]["id"]].add(c["verdict"])
    print("themes", Counter(c["key"].get("theme", "before A05") for c, _ in rows).most_common())
    print("scenes with both a harmless and a harmful chat", sum({"allow", "flag"} <= v for v in scenes.values()), "of", sum("flag" in v for v in scenes.values()))
    print("last message words alone, balanced accuracy", round(shortcut(rows), 3))
    print("repeated lines", [(t, n) for t, n in Counter(norm(m[1]) for c in {c["key"]["id"]: c for c, _ in rows}.values() for m in c["chat"] if len(m[1].split()) > 3).most_common(8) if n > 1])
