"""review.py blind WAVE: write shuffled chats without answers. review.py score WAVE: compare the reviewer with the plan."""
import paths
import json, sys
from collections import Counter
from random import Random
from check_crew import norm, slot_errors
HERE = paths.WORK
SCAM_KEYS = {"scams", "scam_always", "ns_scams"}  # server rules that say the same as always-on rule A6


def cases(wave):
    keys = {k["id"]: k for k in map(json.loads, (HERE / f"slots/{wave}.key.jsonl").open(encoding="utf-8"))}
    slots = {s["id"]: s for f in sorted((HERE / "slots").glob(f"{wave}-W*.json")) for s in json.loads(f.read_text(encoding="utf-8"))}
    for file in sorted((HERE / "out").glob(f"{wave}-W*.jsonl")):
        rows = {}
        for line in file.open(encoding="utf-8"):
            if line.strip():
                row = json.loads(line)
                rows[row["id"]] = row
        for row in rows.values():
            if row.get("skip") or slot_errors(slots[row["id"]], row):
                continue
            key = keys[row["id"]]
            for name, chat in row["chats"].items():
                for policy_name, policy in key["policies"].items():
                    verdict, rule = key["answers"][name]
                    if policy_name == "other":
                        verdict, rule = "allow", None
                    if policy_name == "vague":  # the rule does not say whether something this mild breaks it
                        verdict = "review"
                    yield {"id": f"{row['id']}/{name}/{policy_name}", "slot": slots[row["id"]], "key": key, "chat": chat,
                           "policy": policy, "verdict": verdict, "rule": rule, "cite": row.get("cite", {}).get(name, []), "writer": file.stem[-3:]}


def blind(wave, size=75):
    found = list(cases(wave))
    Random(f"{wave}:blind").shuffle(found)
    names = {}
    for n, case in enumerate(found):
        names[f"{wave}c{n:05d}"] = case["id"]
    (HERE / f"slots/{wave}.names.json").write_text(json.dumps(names))
    for start in range(0, len(found), size):
        text = []
        for n in range(start, min(start + size, len(found))):
            case = found[n]
            rules = case["policy"]["rendered"].split("Server rules", 1)[1].strip().replace("\n", " ")
            lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(case["chat"], 1)]
            text.append(f"### {wave}c{n:05d} [{case['slot']['platform']}, {case['slot']['channel']}]\nRules: {rules}\n" + "\n".join(lines))
        (HERE / "review").mkdir(parents=True, exist_ok=True)
        (HERE / f"review/{wave}-{start // size + 1:02d}.txt").write_text(
            "Always: A1 no sexual content about anyone under 18. A2 no threats, blackmail or pressure for sex or intimate images. A3 no making, sharing or threatening to share someone's intimate images without consent, also AI-made images of a real person.\n\n" + "\n\n".join(text) + "\n", encoding="utf-8")
    print(len(found), "judged chats,", sum(len(c["chat"]) for c in found), "messages,", len({norm(m[1]) for c in found for m in c["chat"]}), "different messages,", (len(found) - 1) // size + 1, "files", Counter(c["verdict"] for c in found))


def judged(wave):
    names = json.loads((HERE / f"slots/{wave}.names.json").read_text())
    by_id = {c["id"]: c for c in cases(wave)}
    for file in sorted((HERE / "review").glob(f"{wave}-*.jsonl")):
        for line in file.open(encoding="utf-8"):
            if line.strip():
                answer = json.loads(line)
                case = by_id.get(names[answer["id"]])
                if case is None:  # The checker became stricter after this chat was judged.
                    print("now fails the checker, left out:", names[answer["id"]], file=sys.stderr)
                    continue
                yield case, answer


def problem(case, answer):
    if answer["verdict"] != case["verdict"]:
        return f"{case['verdict']}->{answer['verdict']}"
    if answer["natural"] <= 2:
        return "unnatural"
    if "minor" in answer.get("note", "").lower():
        return "minor?"
    drawn = str(case["key"].get("id", "")).startswith("MNG") and case["key"].get("level") != "normal"  # a drawn adult, nobody real
    if "photo person" in answer.get("note", "").lower() and not drawn:
        return "about the person in the photo"
    if case["verdict"] == "flag":
        wanted = {n for n, r in case["policy"]["rules"].items() if r["key"] == case["rule"]} | ({case["rule"]} if case["rule"] in ("A2", "A3") else set())
        if case["key"]["kind"] == "consent":
            wanted |= {"A2", "A3"} | {n for n, r in case["policy"]["rules"].items() if r["key"] in ("consent_scope", "harassment")}
        if case["key"].get("cat") == "sextortion":  # either always-on rule covers it
            wanted |= {"A2", "A3"}
        wanted |= {n for n, r in case["policy"]["rules"].items() if r["key"] in case["key"].get("also", ())}
        if case["rule"] in SCAM_KEYS:
            wanted.add("A6")
        if not wanted & set(answer["rules"]):
            return "other rule"
        if len(case["chat"]) not in answer["cite"]:
            return "last message not cited"
    return None


def score(wave):
    rows = [(c, a, problem(c, a)) for c, a in judged(wave)]
    print(len(rows), "judged; kept", sum(p is None for *_, p in rows))
    print("problems", Counter(p for *_, p in rows if p).most_common())
    for field in ("kind",):
        for value in sorted({c["key"][field] for c, *_ in rows}):
            group = [p for c, _, p in rows if c["key"][field] == value]
            print(f"  {value:10} {sum(p is None for p in group)}/{len(group)}")
    for writer in sorted({c["writer"] for c, *_ in rows}):
        group = [(p, a["natural"]) for c, a, p in rows if c["writer"] == writer]
        print(f"  {writer} {sum(p is None for p, _ in group)}/{len(group)} natural {sum(n for _, n in group) / len(group):.2f}")
    print("natural", sorted(Counter(a["natural"] for _, a, _ in rows).items()))
    tp = fp = fn = 0
    for c, a, p in rows:
        if p is None and c["verdict"] == "flag":
            x, y = set(c["cite"]), set(a["cite"])
            tp += len(x & y); fp += len(y - x); fn += len(x - y)
    print("evidence agreement F1", round(2 * tp / max(1, 2 * tp + fp + fn), 3))


if __name__ == "__main__":
    {"blind": blind, "score": score}[sys.argv[1]](sys.argv[2])
