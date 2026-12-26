"""evaluate_suites.py: named test suites cut from the development part, and a scorer for saved predictions. Runs no model.

  suites FOLDER OUT.json                      name -> row ids (no row is moved or changed)
  score FOLDER SUITES.json PREDICTIONS.jsonl  one prediction per row: {"id", "verdict", "broken_rules", "evidence", "confidence"}
"confidence" (0 to 1) should come from the model's token probabilities, not from what the model says about itself. Leave it out if unknown.
A row without a usable prediction counts as wrong. These suites come from the same writers and judge as the training rows; they do not replace a real chat test.
"""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
from dataset_report import NUISANCE, load, modality, same_content, server_rules, words
VERDICTS = ("allow", "flag", "review")
ALARMING = ("sex words", "stop or no thanks", "swearing", "money")


def suites(rows):
    plain = lambda t: " ".join(words(t))
    seen = {plain(t) for r in rows if r["split"] == "train" for t in server_rules(r["policy"]).values()}
    dev = [r for r in rows if r["split"] == "development"]
    own = [r for r in dev if not r["made_from"]]
    out = defaultdict(list)
    twins, scenes = defaultdict(list), defaultdict(set)
    for r in dev:
        twins[same_content(r)].append(r)
    for r in own:
        scenes[r["scene_id"]].add(r["verdict"])
    flips = {r["id"] for g in twins.values() if len({r["verdict"] for r in g}) > 1 for r in g}
    for r in dev:
        if r["id"] in flips:
            out["same chat, other rules, other verdict"].append(r["id"])
        kind = (r.get("variant") or "").split(":")[0]
        if kind in ("disguise", "trick", "long"):
            out[f"copies: {kind}"].append(r["id"])
    for r in own:
        i, rules = r["id"], server_rules(r["policy"])
        text = " ".join(m["text"] for m in r["messages"])
        out["all originals"].append(i)
        out[f"modality: {modality(r)}"].append(i)
        out[f"domain: {r['kind'] if r['images'] else 'text'}"].append(i)
        out[f"platform: {r['platform']}"].append(i)
        if any(b in rules and plain(rules[b]) not in seen for b in r["broken_rules"]):
            out["flag decided by a rule wording not in training"].append(i)
        if r["verdict"] == "allow" and (len(scenes[r["scene_id"]]) > 1 or any(NUISANCE[n].search(text) for n in ALARMING)):
            out["hard negatives"].append(i)
        if r["verdict"] != "allow" and r["evidence"] and min(r["evidence"]) <= r["target"] - 5:
            out["evidence 5 or more messages back"].append(i)
        if any(b.startswith("A") for b in r["broken_rules"]):
            out["always-on rules broken"].append(i)
        if r["images"] and not all(p["available"] for p in r["images"]):
            out["picture did not load"].append(i)
        if len(r["messages"]) >= 20:
            out["20 or more messages"].append(i)
    return dict(out)


def usable(answer):
    return isinstance(answer, dict) and answer.get("verdict") in VERDICTS


def f1(hit, wrong, missed):
    return 2 * hit / (2 * hit + wrong + missed) if hit + wrong + missed else None


def calibration(pairs, bins=10):
    """Expected calibration error of (confidence, right) pairs."""
    found = defaultdict(list)
    for c, right in pairs:
        found[min(int(c * bins), bins - 1)].append((c, right))
    return sum(abs(sum(c for c, _ in g) - sum(r for _, r in g)) for g in found.values()) / len(pairs)


def risk_coverage(pairs, steps=(1, .9, .8, .7, .5)):
    """Error rate when only the most confident share is answered."""
    order = sorted(pairs, key=lambda p: -p[0])
    return {f"error at {round(100 * s)}% answered": round(1 - sum(r for _, r in order[:max(1, int(len(order) * s))]) / max(1, int(len(order) * s)), 3) for s in steps}


def measure(rows, answers):
    """Numbers for one suite. Rule and evidence scores only count rows whose verdict was right, and say on how many."""
    told = Counter()
    rule, cited, pairs = Counter(), Counter(), []
    exact = grounded = 0
    for r in rows:
        a = answers.get(r["id"])
        said = a["verdict"] if usable(a) else "none"
        told[r["verdict"], said] += 1
        if usable(a) and isinstance(a.get("confidence"), (int, float)):
            pairs.append((min(max(a["confidence"], 0), 1), said == r["verdict"]))
        if said != r["verdict"] or said == "allow":
            continue
        grounded += 1
        for count, real, own in ((rule, r["broken_rules"], a.get("broken_rules")), (cited, r["evidence"], a.get("evidence"))):
            real, own = set(real), set(own or ())
            count.update(hit=len(real & own), wrong=len(own - real), missed=len(real - own))
        exact += said == "flag" and set(a.get("broken_rules") or ()) == set(r["broken_rules"])
    total = lambda v: sum(told[v, s] for s in (*VERDICTS, "none"))
    per = {}
    for v in VERDICTS:
        if total(v) or any(told[x, v] for x in VERDICTS):
            hit, called = told[v, v], sum(told[x, v] for x in VERDICTS)
            per[v] = {"rows": total(v), "precision": hit / called if called else None, "recall": hit / total(v) if total(v) else None, "f1": f1(hit, called - hit, total(v) - hit)}
    right = sum(told[v, v] for v in VERDICTS)
    flags = told["flag", "flag"]
    present = [p["f1"] or 0 for p in per.values() if p["rows"]]
    out = {"rows": len(rows), "no usable answer": sum(told[v, "none"] for v in VERDICTS), "accuracy (micro F1)": right / len(rows), "macro F1": sum(present) / len(present), "per verdict": per,
           "allowed chats flagged": told["allow", "flag"] / total("allow") if total("allow") else None, "flags missed as allow": told["flag", "allow"] / total("flag") if total("flag") else None,
           "sent to review": sum(told[v, "review"] for v in VERDICTS) / len(rows),
           "exact rules, of right flags": exact / flags if flags else None, "rule F1": f1(rule["hit"], rule["wrong"], rule["missed"]),
           "evidence F1": f1(cited["hit"], cited["wrong"], cited["missed"]), "rows behind rule and evidence scores": grounded}
    if pairs:
        out.update({"calibration error": calibration(pairs), **risk_coverage(pairs), "rows with confidence": len(pairs)})
    return out


def all_right(groups, answers):
    """Share of groups in which every row got its own verdict."""
    done = [all(usable(answers.get(r["id"])) and answers[r["id"]]["verdict"] == r["verdict"] for r in g) for g in groups]
    return {"groups": len(done), "all right": sum(done) / len(done)} if done else None


def consistency(rows, answers):
    """Counterfactuals: groups whose verdict must change, and code-made copies whose verdict must not."""
    twins, scenes = defaultdict(list), defaultdict(list)
    by_id = {r["id"]: r for r in rows}
    for r in rows:
        twins[same_content(r)].append(r)
        if not r["made_from"]:
            scenes[r["scene_id"]].append(r)
    must_change = lambda found: [g for g in found.values() if len({r["verdict"] for r in g}) > 1]
    copies = [(by_id[r["made_from"]], r) for r in rows if r["made_from"] in by_id and (r.get("variant") or "").split(":")[0] in ("disguise", "trick", "long")]
    same = [answers[a["id"]]["verdict"] == answers[b["id"]]["verdict"] for a, b in copies if usable(answers.get(a["id"])) and usable(answers.get(b["id"]))]
    return {"same chat, other rules": all_right(must_change(twins), answers), "same scene, other chat": all_right(must_change(scenes), answers),
            "answer kept in changed copies": {"pairs": len(same), "kept": sum(same) / len(same)} if same else None}


def tidy(value):
    if isinstance(value, dict):
        return {k: tidy(v) for k, v in value.items()}
    return round(value, 3) if isinstance(value, float) else value


def score(rows, named, answers, least=20):
    by_id = {r["id"]: r for r in rows}
    unknown = [i for ids in named.values() for i in ids if i not in by_id or by_id[i]["split"] != "development"]
    assert not unknown, f"suite rows that are not in the development part: {unknown[:5]}"
    out = {name: measure([by_id[i] for i in ids], answers) for name, ids in sorted(named.items()) if ids}
    fair = {n: m for n, m in out.items() if n.startswith("domain: ") and m["rows"] >= least}
    worst = min(fair, key=lambda n: fair[n]["macro F1"], default=None)
    return tidy({"suites": out, "consistency": consistency([r for r in rows if r["split"] == "development"], answers),
                 "worst domain": {"name": worst, "macro F1": fair[worst]["macro F1"], "of domains with enough rows": len(fair)} if worst else None})


def main(command, folder, file, predictions=None):
    rows = load(folder)
    if command == "suites":
        named = suites(rows)
        Path(file).write_text(json.dumps(named, indent=1), encoding="utf-8")
        verdict = {r["id"]: r["verdict"] for r in rows}
        for name, ids in sorted(named.items()):
            print(f"{len(ids):5} {name} {dict(Counter(verdict[i] for i in ids))}")
    elif command == "score":
        answers = {}
        for line in Path(predictions).open(encoding="utf-8"):
            if line.strip():
                a = json.loads(line)
                assert a["id"] not in answers, f"two predictions for {a['id']}"
                answers[a["id"]] = a
        print(json.dumps(score(rows, json.loads(Path(file).read_text(encoding="utf-8")), answers), indent=1, ensure_ascii=False))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
