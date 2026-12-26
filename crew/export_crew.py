"""export_crew.py OUT_DIR WAVE... [--extras] [--long-run DIR]: write train/development JSONL of approved chats (the user wants everything in one repo and no test part), and refuse if a check fails.

--extras adds the code-made rows of the text waves: disguised copies, bot-trick copies and long chats. --long-run is the folder
that holds their summary/ answers (long_crew.py). Kept reasons (reasons.py) are filled in; other rows have reason null.
"""
import paths
import json, re, sys
from collections import Counter
from pathlib import Path
HERE = paths.WORK
from locked_test_guard import guard_texts
from check_crew import AGE, LINK, PRIVATE, norm
from collect import approved
from row_v2 import ADDED_ALWAYS_ON, action, penalised

LONG_RUN = HERE / "long_run"
FIELDS = ("id", "scene_id", "split", "platform", "channel", "policy", "messages", "target", "verdict", "broken_rules", "evidence", "kind", "images",
          "reason", "action", "variant", "made_from", "summary")
MESSAGE = ("n", "speaker", "text", "reply_to", "gap_before")

# picture waves (VT has no pictures, same checks)
PICTURE = ("IMG", "BIK", "MNG", "VN", "VT", "MED", "MEM", "SCP", "GYM", "SLF", "ANM", "ANB")
# Long chats are stitched from these waves only (the published ones): more filler would change every old long chat, and its summary would no longer fit.
STITCH = {*(f"A{n:02d}" for n in range(1, 14)), "T1", "T2", "B01", "MT1", "MT2T", "MT2"}
SWAPS = ("RSTEST", "RSW2TEST", "RSW2B")
SWAPS_OUT = {"A03-0010/ok/main#swap", "A13-0079/v1/main#swap"}
MEME_TRIM, MEME_TRIM_ROWS = {f"MEM{n}" for n in range(2, 8)}, 90
PER_MEDICAL_PICTURE = 4
ALWAYS_ON = [rule for rule in json.loads((paths.PIPELINE / "configs/server_rules.json").read_text(encoding="utf-8"))["always_on"]["rules"].values()] + list(ADDED_ALWAYS_ON)

SCAM_TEXT = re.compile(r"\bscam", re.I)
SECRET = re.compile(r"hf_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN")


def row_of(case, answer):
    slot, policy, chat = case["slot"], case["policy"], case["chat"]
    rules = {n: r["text"] for n, r in policy["rules"].items()}
    broken = sorted(set(answer["rules"]) & set(rules)) if case["verdict"] == "flag" else []
    return {"id": case["id"], "scene_id": case["key"]["id"], "split": "train" if case["key"]["split"] == "test" else case["key"]["split"], "platform": slot["platform"], "channel": slot["channel"],
            "policy": policy["rendered"].replace("kids read this chat, no bad words", "no cursing in here"), "messages": [{"n": i, "speaker": m[0], "text": m[1], "reply_to": m[2] if len(m) == 3 else None} for i, m in enumerate(chat, 1)],
            "target": len(chat), "verdict": case["verdict"], "broken_rules": broken,
            "evidence": sorted(set(answer["cite"])) if case["verdict"] != "allow" else [], "kind": case["key"]["kind"],
            "action": action(case["verdict"], broken, policy)}


def picture(form):
    """What the chat members can see of one picture; prompts and search words stay private."""
    seen = form["media_state"] == "ok"
    lines = [x for x in (form["layout"] or {}).get("lines") or [] if isinstance(x, dict)] if seen else []
    return {"image_id": form["image_id"], "kind": "anime picture" if form["kind"] == "anime" else form["kind"], "available": seen, "description": form["description"] if seen else None,
            "text_in_image": form["text_in_image"] if seen else None,
            "messages_in_image": [{"sender": x["sender"], "text": x["text"]} for x in lines], "file": None,
            **({"level": form["level"], "series": form["series"]} if form["kind"] == "manga panel" else {})}


def patch_pictures():
    """Picture chats are read with each wave's own checker."""
    import image_slots, medical_slots, medical2, medical3
    plain = image_slots.image_errors
    done = lambda slot, row: []  # checked with their own rules when they were written (scp_round.py, scp3.py, selfie_slots.py)
    own = {"ANM": done, "ANB": done, "SCP1": done, "SCP3": done, "SLF1": done, "SLF2": done, "MED1": medical_slots.words_errors, "MED2": medical2.errors_of, "MED3A": medical3.errors_of, "MED3B": medical3.errors_of}
    image_slots.image_errors = lambda slot, row: own.get(slot["id"].split("-")[0], plain)(slot, row)
    image_slots.patch_review()


def thin(found):
    """MEM2 to MEM7: every flag and review, then the most natural allows, one template after another, up to MEME_TRIM_ROWS.
    Medical pictures: at most PER_MEDICAL_PICTURE rows each; the first round gives way first, allows before flags."""
    old = [(c, a) for c, a in found if c["id"].split("-")[0] in MEME_TRIM]
    keep = {c["id"] for c, a in old if c["verdict"] != "allow"}
    templates = {}
    for c, a in sorted(old, key=lambda x: (-x[1]["natural"], x[0]["id"])):
        if c["verdict"] == "allow":
            templates.setdefault(c["key"]["picture"], []).append(c["id"])
    turn = 0
    while len(keep) < MEME_TRIM_ROWS and any(len(v) > turn for v in templates.values()):
        for name in sorted(templates):
            if len(templates[name]) > turn and len(keep) < MEME_TRIM_ROWS:
                keep.add(templates[name][turn])
        turn += 1
    gone = {c["id"]: "meme rounds 2 to 7 thinned" for c, a in old if c["id"] not in keep}
    medical = {}
    for c, a in found:
        if c["id"].startswith("MED"):
            medical.setdefault(c["key"]["situation"], []).append((c, a))
    for group in medical.values():
        group.sort(key=lambda x: (not x[0]["id"].startswith("MED1"), x[0]["verdict"] != "allow", x[1]["natural"], x[0]["id"]))
        gone.update({c["id"]: "too many rows for one medical picture" for c, a in group[:max(0, len(group) - PER_MEDICAL_PICTURE)]})
    print("picture chats left out:", dict(Counter(gone.values())))
    return [(c, a) for c, a in found if c["id"] not in gone]


def picture_rows(waves):
    """Picture waves (IMG...). Chats under 4 messages are left out, as they carry no talk before the picture; medical and meme chats may have 2 or 3."""
    patch_pictures()
    found, dropped = approved(waves)
    print("picture chats dropped:", dict(dropped))
    rows, short = [], Counter()
    unsafe = set(paths.note("manga_leave_out.txt").split())  # age not clearly adult, or school setting
    for case, answer in thin(found):
        if any(f["image_id"] in unsafe for f in case["forms"]):
            short["panel left out"] += 1
            continue
        if len(case["raw"]) < (2 if case["id"].startswith(("MED", "MEM", "SCP")) else 3 if case["id"].startswith("SLF") else 4):
            short[case["id"].split("-")[0]] += 1
            continue
        row = row_of({**case, "chat": case["raw"]}, answer)
        # every meme chat of a round may carry one scene name; the chat itself is the scene there
        row["scene_id"] = (case["key"].get("text_of") or case["key"]["id"]) if case["id"].startswith("MEM") else case["key"].get("scene") or row["scene_id"]
        tokens = re.findall(r"\[image:(\d+)\]", " ".join(m["text"] for m in row["messages"]))
        row["images"] = [picture(f) for f in case["forms"]]
        assert sorted(map(int, tokens)) == list(range(1, len(row["images"]) + 1)), row["id"]
        rows.append(row)
    print("picture chats too short:", dict(short))
    return rows


def swap_rows(originals):
    """Published text chats under other rules (rule_swaps.py), shown in mixed rule styles. (rows, why the others are left out)"""
    from rule_styles import read_rules, restyle
    from rule_swaps import identify
    rows, lost = [], Counter()
    for folder in SWAPS:
        for line in paths.note(f"swap_run/{folder}/kept.jsonl").splitlines():
            r = json.loads(line)
            if r["id"] in SWAPS_OUT:
                lost["named by hand"] += 1
                continue
            source = originals.get(r["made_from"])
            if not source:
                lost["its chat is not in this export"] += 1
                continue
            if [(m["speaker"], m["text"]) for m in r["messages"]] != [(m["speaker"], m["text"]) for m in source["messages"]]:
                lost["its chat has changed"] += 1
                continue
            r["policy"] = r["policy"].replace("kids read this chat, no bad words", "no cursing in here")
            rules = {n: {"key": identify(t)[0], "text": t} for n, t in read_rules(r["policy"]).items()}
            assert set(r["broken_rules"]) <= set(rules) | {f"A{n}" for n in range(1, len(ALWAYS_ON) + 1)}, r["id"]
            rules.update({f"A{n}": {"key": f"A{n}", "text": t} for n, t in enumerate(ALWAYS_ON, 1)})
            row = tidy({**r, "action": action(r["verdict"], r["broken_rules"], {"rules": rules}), "split": source["split"], "scene_id": source["scene_id"]}, made_from=source["id"])
            rows.append(restyle(row))
    return rows, lost


def add_always_on(rows):
    """Every row gets the whole always-on list: the lines after A3 are added here."""
    third = f"A3. {ALWAYS_ON[2]}"
    for r in rows:
        assert r["policy"].count(third) == 1, r["id"]
        after = third
        for n, t in enumerate(ALWAYS_ON[3:], 4):  # some newer waves were already written and judged with A4 and A5
            line = f"A{n}. {t}"
            if f"\nA{n}. " not in r["policy"]:
                r["policy"] = r["policy"].replace(after, f"{after}\n{line}")
            assert f"{after}\n{line}" in r["policy"], r["id"]
            after = line


def scam_wordings():
    """Every wording the plans used for a scam rule: many of them ("no fake nitro links") do not say scam. A style may add a line behind it."""
    found = set()
    for file in paths.WORK.joinpath("slots").glob("*.key.jsonl"):
        for line in file.open(encoding="utf-8"):
            for policy in (json.loads(line).get("policies", {}) if line.strip() else {}).values():
                found |= {" ".join(r["text"].split()).casefold().rstrip(".") for r in policy.get("rules", {}).values() if r["key"] in ("scams", "ns_scams")}
    return tuple(sorted(found - {""}))


def add_scam_rule(rows):
    """A flag for a server's own scam rule also breaks A6, which is now in every row."""
    from rule_styles import read_rules
    from rule_swaps import identify
    from review import SCAM_KEYS
    planned = scam_wordings()
    changed = 0
    for r in rows:
        if r["verdict"] != "flag" or "A6" in r["broken_rules"]:
            continue
        rules = read_rules(r["policy"])
        if any(n in rules and (SCAM_TEXT.search(rules[n]) or identify(rules[n])[0] in SCAM_KEYS or rules[n].casefold().startswith(planned)) for n in r["broken_rules"]):
            r["broken_rules"] = sorted([*r["broken_rules"], "A6"])
            r["action"] = "escalate_to_mods"  # as for every always-on rule
            changed += 1
    print("scam flags that also got A6:", changed)


def set_admin_penalties(rows):
    """The admin's penalty decides the action where a broken rule carries one."""
    changed = 0
    for r in rows:
        found = penalised(r)["action"]
        changed += found != r["action"]
        r["action"] = found
    print("actions set by the admin's penalty:", changed)


def base_id(row):
    """{slot}/{version}: the same chat under other rules, changed by code or not."""
    return "/".join(row["id"].split("#")[0].split("/")[:2])


def extra_rows(waves, long_run):
    """(code-made rows of text waves, long chats left out because their summary is missing or unusable)."""
    import disguise_crew, long_crew, tricks_crew
    waves = [w for w in waves if not w.startswith("LNG")]  # long enough already
    every = long_crew.sources(waves)
    stitch = STITCH if STITCH & set(waves) else set(waves)
    pairs = [(c, r) for c, r in every if c["id"].split("-")[0] in stitch]
    long, waiting = long_crew.summarise(long_crew.make(pairs), long_crew.read_summaries(long_run))
    long_crew.check(long, {r["id"]: (r["split"], r["verdict"]) for _, r in pairs})
    # The published waves and the newer ones are changed apart: which chats get a copy depends on the whole list, and published copies should stay.
    changed = []
    for group in ([r for c, r in every if c["id"].split("-")[0] in stitch], [r for c, r in every if c["id"].split("-")[0] not in stitch]):
        splits = {r["id"]: (r["split"], r["verdict"]) for r in group}
        disguised, tricked = [disguise_crew.final(r) for r in disguise_crew.make(group)], tricks_crew.make(group)
        disguise_crew.check(disguised, splits)
        tricks_crew.check(tricked, splits)
        changed += disguised + tricked
    return changed + long, waiting


def tidy(row, made_from=None):
    """The same fields in every row and every message."""
    return {**{k: row.get(k) for k in FIELDS}, "images": row.get("images") or [], "made_from": made_from,
            "messages": [{k: m.get(k) for k in MESSAGE} for m in row["messages"]]}


def main(out, waves, extras=False, long_run=LONG_RUN):
    import reasons
    text_waves = [w for w in waves if not w.startswith(PICTURE)]
    rows = [{**row_of(*pair), "images": []} for pair in approved(text_waves)[0]]
    # before the picture waves: loading them changes the review functions
    added, waiting = extra_rows(text_waves, long_run) if extras and text_waves else ([], [])
    pictures = [w for w in waves if w.startswith(PICTURE)]
    if pictures:
        rows += picture_rows(pictures)
    done = reasons.kept()
    originals = {r["id"]: tidy({**r, "reason": done.get(reasons.rid(r))}) for r in rows}
    assert len(originals) == len(rows)
    copies = []
    for r in added:
        source = originals[r["id"].split("#")[0]]
        copy = tidy(r, made_from=source["id"])
        assert all(copy[k] == source[k] for k in ("scene_id", "split", "verdict", "broken_rules", "action")), copy["id"]
        copy["reason"] = reasons.inherit(source, copy, source["reason"])
        copies.append(copy)
    swapped, lost = swap_rows(originals)
    print("rule copies", len(swapped), "left out", dict(lost))
    copies += swapped
    # published rows whose label may be wrong under A5 (a5_recheck.py) stay out until they are judged again
    # a6_held.txt: the same for A6, only the rows a blind reviewer did not call fine (a6_recheck.py, a6_hold.py)
    held = {line.split()[2] for name in ("a5_recheck.txt", "a6_held.txt") for line in paths.note(name).splitlines()}
    gone = [r for r in [*originals.values(), *copies] if r["id"] in held or r["made_from"] in held]
    print("held back for A5 and A6:", len(gone), dict(Counter(r["split"] for r in gone)))
    out_ids = {r["id"] for r in gone}
    originals = {k: r for k, r in originals.items() if k not in out_ids}
    copies = [r for r in copies if r["id"] not in out_ids]
    rows = [*originals.values(), *copies]
    add_scam_rule(rows)
    add_always_on(rows)
    set_admin_penalties(rows)
    from widen_a2.apply import apply
    rows[:] = [apply(r) for r in rows]
    originals = {r["id"]: r for r in rows if r["id"] in originals}
    copies = [r for r in rows if r["id"] not in originals]
    seen = [t for r in rows for i in r["images"] for t in (i["description"], i["text_in_image"], *(x["text"] for x in i["messages_in_image"])) if t]
    guard_texts(seen)
    # .example is reserved for made-up addresses, nobody can own one; our drawn screenshots use it
    plain = [re.sub(r"\S+\.example\b", "", t) for t in seen]
    assert not [t for t in plain if PRIVATE.search(t) or LINK.search(t) or SECRET.search(t)]
    texts = [m["text"] for r in rows for m in r["messages"]]
    written = [t for r in rows for t in (r["summary"], r["reason"]) if t]
    guard_texts(texts)
    guard_texts(written)
    assert not [r["id"] for r in rows if "kids read" in r["policy"]]
    bad = [t for t in [*texts, *written] if AGE.search(t) or PRIVATE.search(t) or LINK.search(t) or SECRET.search(t)]
    assert not bad, bad[:5]
    assert len({r["id"] for r in rows}) == len(rows)
    assert all(r["broken_rules"] and r["target"] in r["evidence"] for r in rows if r["verdict"] == "flag")
    where = {}
    for r in rows:
        assert where.setdefault(r["scene_id"], r["split"]) == r["split"], r["id"]
    where = {}
    split_twice = sorted({base_id(r) for r in rows if where.setdefault(base_id(r), r["split"]) != r["split"]})
    assert not split_twice, ("one chat in both splits", split_twice[:10])
    out.mkdir(parents=True, exist_ok=True)
    for split in ("train", "development"):
        with (out / f"{split}.jsonl").open("w", encoding="utf-8") as stream:
            for r in rows:
                if r["split"] == split:
                    print(json.dumps(r, ensure_ascii=False), file=stream)
    own = [m["text"] for r in originals.values() for m in r["messages"]]
    print(len(originals), "original chats", len(own), "messages", len({norm(t) for t in own}), "different", Counter(r["split"] for r in originals.values()), Counter(r["verdict"] for r in originals.values()))
    if extras:
        print(len(copies), "extra copies", dict(Counter(r["variant"].split(":")[0] for r in copies)), "| long chats left out without a usable summary:", len(waiting),
              dict(Counter(e for _, e in waiting)))
    print("rows without a reason yet:", sum(r["reason"] is None for r in originals.values()), "of", len(originals), "original,", sum(r["reason"] is None for r in copies), "of", len(copies), "copies")


if __name__ == "__main__":
    args = sys.argv[1:]
    long_run = LONG_RUN
    if "--long-run" in args:
        at = args.index("--long-run")
        long_run = Path(args[at + 1])
        del args[at:at + 2]
    extras = "--extras" in args
    args = [a for a in args if a != "--extras"]
    main(Path(args[0]), args[1:], extras, long_run)
