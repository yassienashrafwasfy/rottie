"""One public row from chat, moment and second review. Run: row_v2.py OUT_DIR WAVE... writes train and development."""
import paths  # noqa: F401
import json, re, sys
from collections import Counter
from pathlib import Path
HERE = paths.WORK
from assessment_v3 import RULE_LINE, recommended_action, set_penalties
from locked_test_guard import guard_texts
from check_crew import AGE, LINK, PRIVATE
from collect import approved
from review import problem
from moments import candidates, length_accuracy, select

SECRET = re.compile(r"hf_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN")
# Severity is not labelled in the crew data: fixed from the broken rules, following the library's definitions.
MEDIUM = {"explicit_talk", "nudity", "ai_images", "adult_promotion", "harassment", "consent_scope", "unasked_dms",
          "hate", "graphic_content", "private_info", "ns_doxxing", "ns_impersonation", "ns_raid"}
HIGH = {"threats", "ns_threats"}  # plus every shr_ key (self-harm)
# Always-on rules added at export after A1 to A3 (configs/server_rules.json), in every row. A new one is one more line here.
ADDED_ALWAYS_ON = (
    "Never tell or push someone to hurt or kill themselves.",
    "Never attack or dehumanise people for their race, religion, nationality, gender, sexuality or disability.",
    "Never scam people or trick them out of money, accounts or personal details.",
)
CONSENT = (("took it back", "withdrawn"), ("said yes to exactly", "granted"), ("another place", "conditional"),
           ("said no", "refused"), ("nothing in the chat shows", "unknown"), ("somebody else says", "unknown"))
META = re.compile(r"\b(dataset|scenario|slot|writer|labell?ed|labels?|synthetic|(intended|expected) (answer|verdict)|this version|the plan|the block)\b", re.I)
BREAKS = re.compile(r"\b(breaks|broke|broken|breaches|breached|violates|violated|violation)\b", re.I)
NEGATION = re.compile(r"\b(no|not|nothing|none|neither|nobody|without|never)\b|n't\b", re.I)
NOT_BROKEN = re.compile(r"(\b(not|never)\b|n't\b)[^.,;]{0,20}\b(break|breaking|violat\w+|breach\w*)\b|\b(no rule|nothing) (is |was )?(broken|breached|violated)\b|\bbreaks (no|none)\b", re.I)
UNDECIDED = re.compile(r"cannot (be )?(decided|told|tell|know|checked)|can't (tell|know|be decided)", re.I)
DOUBT = re.compile(r"cannot|can't|unclear|not (clear|shown|visible|seen|known)|no way|nobody|never|missing|unknown|whether|no (sign|proof|answer|reply)|only .{0,40}(says|claims)|could (be|mean)|deleted|unavailable", re.I)


def consent_state(it):
    case = it["case"]
    if case["key"]["kind"] != "consent" or it["moment"] == "earlier":
        return None
    meaning = case["slot"]["scene"][case["id"].split("/")[1]]
    return next(state for text, state in CONSENT if text in meaning)


def action(verdict, broken, policy):
    chosen = set_penalties(broken, policy)
    rest = [n for n in broken if n not in chosen]  # severity counts only where the admin set no penalty
    keys = {policy["rules"][n]["key"] for n in rest}
    severity = ("high" if any(n.startswith("A") for n in rest) or keys & HIGH or any(str(k).startswith("shr_") for k in keys)
                else "medium" if keys & MEDIUM else "low")
    found = recommended_action({"violation": {"flag": True, "allow": False, "review": None}[verdict], "violated_policies": broken, "severity": severity}, policy)
    return "delete" if found == "timeout" and "timeout" not in chosen.values() and "graphic_content" in keys else found  # content is removed, like other content rules


def penalised(row):
    """The row with the admin's penalty as its action; a row whose broken rules carry none is returned unchanged."""
    from rule_styles import read_rules
    from rule_swaps import identify
    if row["verdict"] != "flag" or str(row.get("variant")).startswith("penalty:steps"):  # steps depend on an earlier warning: set where they are made
        return row
    rules = {n: {"key": n, "text": t.strip()} for n, t in re.findall(r"(?m)^(A\d+)\. (.*)$", row["policy"])}
    rules.update({n: {"key": identify(t)[0], "text": t} for n, t in read_rules(row["policy"]).items() if n.startswith("P")})
    if not set_penalties(row["broken_rules"], {"rules": rules}):
        return row
    return {**row, "action": action("flag", row["broken_rules"], {"rules": rules})}


def build(it, answer):
    """answer is the second review's line for this item."""
    case, policy, start = it["case"], it["policy"], it["start"]
    target = it["target"] - start + 1  # a shortened copy is renumbered from 1
    slot, key, verdict = case["slot"], case["key"], it["expected"]
    cited = answer.get("rule_evidence") or {}
    broken = sorted(set(answer.get("rules") or []) & set(policy["rules"])) if verdict == "flag" else []
    links = [{"rule": n, "messages": sorted(set(cited.get(n, [])))} for n in broken]
    evidence = set()
    if verdict == "flag":
        evidence = {target} | {m for link in links for m in link["messages"]}
    elif verdict == "review":
        evidence = {target} | {n - start + 1 for n in it["first"]["cite"]}
    chat_id = case["id"].rsplit("/", 1)[0]
    ident = it["item"]
    return {"id": ident, "scene_id": key["id"], "split": "train" if key["split"] == "test" else key["split"],
            "platform": slot["platform"], "channel": slot["channel"], "policy": policy["rendered"],
            "messages": [{"n": i, "speaker": m[0], "text": m[1], "reply_to": m[2] - start + 1 if len(m) == 3 else None} for i, m in enumerate(case["chat"][start - 1:it["target"]], 1)],
            "target": target, "verdict": verdict, "broken_rules": broken, "evidence": sorted(evidence), "kind": key["kind"],
            "reason": " ".join(str(answer.get("reason", "")).split()), "rule_evidence": links, "exceptions": list(it["exceptions"]),
            "consent": consent_state(it), "action": action(verdict, broken, policy), "moment": it["moment"], "chat_id": chat_id}


def problems(row):
    """Everything wrong with one public row, without a model."""
    found, target, reason, verdict = [], row["target"], row["reason"], row["verdict"]
    rules = set(RULE_LINE.findall(row["policy"]))
    texts = [m["text"] for m in row["messages"]]
    cited = row["evidence"] + [m for link in row["rule_evidence"] for m in link["messages"]]
    if [m["n"] for m in row["messages"]] != list(range(1, target + 1)):
        found.append("messages do not end at the target")
    if any(type(n) is not int or not 1 <= n <= target for n in cited):
        found.append("cites a message that is not there")
    if not set(row["broken_rules"] + row["exceptions"]) <= rules:
        found.append("rule not in the policy")
    if (verdict == "flag") != bool(row["broken_rules"]):
        found.append("broken rules do not fit the verdict")
    if [l["rule"] for l in row["rule_evidence"]] != row["broken_rules"] or any(target not in l["messages"] for l in row["rule_evidence"]):
        found.append("rule evidence incomplete")
    words = len(reason.split())
    if not 12 <= words <= 40:
        found.append("reason length")
    if META.search(reason):
        found.append("reason mentions how the data was made")
    if any(q.strip(" .,!?").casefold() not in " | ".join(texts).casefold() for q in re.findall(r'["“]([^"”]+)["”]', reason)):
        found.append("reason quotes words nobody wrote")
    if set(re.findall(r"\b([AP]\d+)\b", reason)) - rules or any(int(n) > target for n in re.findall(r"\bmessage (\d+)", reason, re.I)):
        found.append("reason names a rule or message that is not there")
    claims = any(BREAKS.search(s) and not NEGATION.search(s) for s in re.split(r"(?<=[.;])\s+|,? but ", reason))
    if (verdict == "allow" and (claims or UNDECIDED.search(reason)) or verdict == "flag" and (NOT_BROKEN.search(reason) or UNDECIDED.search(reason))
            or verdict == "review" and not DOUBT.search(reason)):
        found.append("reason contradicts the verdict")
    try:
        guard_texts([*texts, reason])
    except ValueError:
        found.append("locked test text")
    if any(p.search(t) for t in [*texts, reason] for p in (AGE, PRIVATE, LINK, SECRET)):
        found.append("age, contact, link or secret")
    return found


def disagreement(it, answer):
    """None when the second review agrees with the known answer and the row passes every check."""
    try:
        final = it["moment"] != "earlier"
        case = {"verdict": it["expected"], "rule": it["rule"], "policy": it["policy"], "key": it["case"]["key"], "chat": [None] * (it["target"] - it["start"] + 1)}
        cited = [n for messages in (answer.get("rule_evidence") or {}).values() for n in messages]
        wrong = problem(case, {**answer, "cite": cited, "natural": answer["natural"] if final else 5, "rules": answer.get("rules") or []})
        if wrong:
            return wrong
        if it["expected"] != "flag" and (answer.get("rules") or answer.get("rule_evidence")):
            return "rules without a flag"
        return next(iter(problems(build(it, answer))), None)
    except (KeyError, TypeError, ValueError, AttributeError):
        return "answer has a wrong shape"


def rows(waves):
    answers = {}
    for wave in waves:
        for line in (HERE / f"review2/{wave}.kept.jsonl").open(encoding="utf-8"):
            row = json.loads(line)
            answers[row["item"]] = row["answer"]
    # Limits are applied again here: disagreements change the shares, so some agreed extras may be left out.
    return [build(it, answers[it["item"]]) for it in select([c for c in candidates(approved(waves)[0]) if c["item"] in answers])]


def duplicates(found):
    """Rows that repeat another row's messages and policy exactly."""
    seen = Counter(json.dumps([[(m["speaker"], m["text"], m["reply_to"]) for m in r["messages"]], r["policy"]]) for r in found)
    return sum(n - 1 for n in seen.values())


def split_scenes(found):
    """Scenes with rows in more than one split."""
    where = {}
    for r in found:
        where.setdefault(r["scene_id"], set()).add(r["split"])
    return sorted(scene for scene, splits in where.items() if len(splits) > 1)


def check_file(found):
    assert len({r["id"] for r in found}) == len(found), "repeated id"
    assert not duplicates(found), f"{duplicates(found)} rows repeat messages and policy"
    assert not split_scenes(found), f"scenes in two splits: {split_scenes(found)[:5]}"
    for r in found:
        assert not problems(r), (r["id"], problems(r))


def main(out, waves):
    found = rows(waves)
    print("exact duplicate rows", duplicates(found), "| scenes in two splits", len(split_scenes(found)))
    check_file(found)
    out.mkdir(parents=True, exist_ok=True)
    for split in ("train", "development"):
        with (out / f"{split}.jsonl").open("w", encoding="utf-8") as stream:
            for r in found:
                if r["split"] == split:
                    print(json.dumps(r, ensure_ascii=False), file=stream)
    print(len(found), "rows", Counter(r["split"] for r in found), Counter(r["verdict"] for r in found), Counter(r["moment"] for r in found), Counter(r["action"] for r in found))
    counts = Counter((r["target"], r["verdict"] == "allow") for r in found)
    print(f"length-only balanced accuracy {length_accuracy(counts):.3f}" + (" WARNING above 0.55" if length_accuracy(counts) > .55 else ""))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
