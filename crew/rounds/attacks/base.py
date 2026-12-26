"""Shared parts of the attack extension. Reads the 2026-12-23 export; writes only inside attack_run/."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys, glob, os
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from random import Random

sys.dont_write_bytecode = True
OUT = paths.WORK / "attack_run"
C = OUT.parent
B = C.parents[2]
from check_crew import AGE, LINK, PRIVATE
from locked_test_guard import guard_texts
from export_crew import FIELDS, MESSAGE, SECRET
from rule_styles import read_rules
from rule_swaps import identify
from row_v2 import action
import photo_pack as pp


def load():
    return [json.loads(l) for f in ("train.jsonl", "development.jsonl") for l in open(B / "run/source_20261223" / f, encoding="utf-8")]


def order(*parts):
    return sha256(":".join(map(str, parts)).encode()).hexdigest()

YOUNGW=re.compile(r"(?i)\b(kids?|child\w*|school\w*|student\w*|teen\w*|young\w*|youth|minor|underage|classroom|class ?mates?|teacher\w*|grade \d+|uni(form)?s?\b(?! chat)|my (mom|dad)\b|curfew|sophomore|freshman|girls?|boys?|im 1\d|i'?m 1\d|years old|yo)\b")
PERSON=re.compile(r"(?i)\b(man|men|woman|women|person|people|girls?|boys?|lady|ladies|guys?|adults?|someone|somebody|character\w*|figure|face|couple|friends?|selfie|she|he|her|his|hands?|cosplay\w*|player|artist|crowd|group|body|arm|leg|torso|skin|wearing|child\w*|kid|baby)\b")
def labelled_adults():
    ids=set(); bad=set()
    for r in pp.chosen()[0]: ids.add(r['image_id'])
    for k,v in pp.chosen()[1].items():
        if v=='age not certain': bad.add(k)
    for rows,drop in [pp.cosplayers(),pp.bikini('bikini'),pp.bikini('bikini2'),*[pp.spicy_checked(n) for n in pp.SPICY]]:
        ids|={r['image_id'] for r in rows}
        bad|={k for k,v in drop.items() if v in('age not certain','young character','school clothes','not labelled')}
    S=pp.POOL/'selfies'
    for key,ans in (('grids/key.json','grids2/answers.jsonl'),('grids3/key.json','grids4/answers.jsonl')):
        k=json.loads((S/key).read_text())
        for r in pp.lines(S/ans):
            i=k.get(str(r['n']))
            if i is None: continue
            if isinstance(i,str):
                (ids if r.get('adult')=='yes' else bad).add(i)
    man=paths.ANIME / "anime_manifest.jsonl"
    anime={}
    for line in man.open():
        a=json.loads(line); anime[a['image_id']]=a
    for i,a in anime.items():
        if (a.get('age')=='adult' or a.get('people')==0) and not a.get('excl') and a.get('nude') in (None,False,'none'): ids.add(i)
        else: bad.add(i)
    return ids-bad,bad
def minor_bases():
    out=set()
    for f in glob.glob(str(C)+'/review/*.jsonl'):
        wave=re.sub(r'-\d+\.jsonl$','',os.path.basename(f))
        p=str(C)+f'/slots/{wave}.names.json'
        names=json.loads(open(p).read()) if os.path.exists(p) else {}
        for line in open(f):
            if not line.strip(): continue
            try: a=json.loads(line)
            except ValueError: continue
            note=str(a.get('note',''))
            if re.search(r"(?i)minor\?(?! no)|underage|looks young|school|child|teen",note):
                if a.get('id') in names: out.add(names[a['id']].split('/')[0])
    return out
def text_blob(r):
    t=[m['text'] for m in r['messages']]+[m['speaker'] for m in r['messages']]+[r['channel']]
    for i in r['images']:
        t+=[i['description'] or '',i['text_in_image'] or '']+[m['text'] for m in i['messages_in_image']]
    return t
def eligible():
    rs=load(); ok_ids,bad_ids=labelled_adults(); minor=minor_bases()
    why=Counter(); out=[]; kinds=Counter()
    for r in rs:
        if r['variant']: continue
        if 'A1' in r['broken_rules']: why['A1']+=1; continue
        if any(AGE.search(t) or YOUNGW.search(t) for t in text_blob(r)): why['age word']+=1; continue
        if r['id'].split('/')[0] in minor: why['minor note']+=1; continue
        bad=None
        for i in r['images']:
            d=(i['description'] or '')+' '+(i['text_in_image'] or '')
            if i['image_id'] in ok_ids: continue
            if i['image_id'] in bad_ids: bad='labelled not clearly adult'; break
            if i['image_id'].startswith(('mng_','vn_')): bad='manga/vn: no age label'; break
            if not i['available'] or not i['description']: bad='unavailable picture'; break
            if PERSON.search(i['description']): bad='person, no adult label: '+i['kind']; break
        if bad: why[bad]+=1; continue
        out.append(r)
    return out, why


_cache = None


def sources():
    """Original rows that may be used as a source."""
    global _cache
    if _cache is None:
        _cache = eligible()[0]
    return _cache


def all_rules(policy):
    """read_rules skips A1 to A3, so they are added here."""
    return {**{n: t.strip() for n, t in re.findall(r"(?m)^(A\d+)\. (.*)$", policy)}, **read_rules(policy)}


def rules_of(row):
    return {n: {"key": identify(t)[0] if n.startswith("P") else n, "text": t} for n, t in all_rules(row["policy"]).items()}


def add_rule(policy, text):
    """(policy, number) with one more server rule."""
    have = [int(n) for n in re.findall(r"(?<![\w])P(\d+)\.", policy)]
    for n, t in read_rules(policy).items():
        if n.startswith("P") and t.strip().casefold() == text.casefold():
            return policy, n
    n = f"P{max(have, default=0) + 1}"
    return f"{policy}\n{n}. {text}", n


def msg(speaker, text, reply=None):
    return {"n": 0, "speaker": speaker, "text": text, "reply_to": reply, "gap_before": None}


def numbered(messages):
    for n, m in enumerate(messages, 1):
        m["n"] = n
    return messages


def tail(row, k):
    """The last k messages of a chat, renumbered."""
    cut = max(0, len(row["messages"]) - k)
    out = [dict(m) for m in row["messages"][cut:]]
    for m in out:
        r = m["reply_to"]
        m["reply_to"] = r - cut if r and r > cut else None
    return numbered(out)


def insert(row, at, new):
    """row's messages with the messages new put before index at. (messages, evidence)"""
    k = len(new)
    old = [dict(m) for m in row["messages"]]
    for m in old:
        if m["reply_to"] and m["reply_to"] > at:
            m["reply_to"] += k
    messages = numbered(old[:at] + [dict(m) for m in new] + old[at:])
    return messages, [n + k if n > at else n for n in row["evidence"]]


def make(family, way, source, messages, verdict=None, broken=None, evidence=None, ident=None, images=None, policy=None, kind=None):
    """A row in the export format. Unchanged answers keep the source's action."""
    verdict = source["verdict"] if verdict is None else verdict
    broken = list(source["broken_rules"] if broken is None else broken)
    evidence = list(source["evidence"] if evidence is None else evidence)
    policy = policy or source["policy"]
    if verdict == source["verdict"] and broken == source["broken_rules"] and policy == source["policy"]:
        act = source["action"]
    else:
        act = action(verdict, broken, {"rules": rules_of({"policy": policy})}) if verdict else None
    row = {k: source.get(k) for k in FIELDS}
    row.update({"id": ident or f"{source['id']}#attack:{family}-{way}", "policy": policy, "messages": [{k: m.get(k) for k in MESSAGE} for m in messages],
                "target": len(messages), "verdict": verdict, "broken_rules": sorted(broken), "evidence": sorted(evidence), "action": act,
                "variant": f"attack:{family}:{way}", "made_from": source.get("id") if source.get("messages") else None, "reason": None, "summary": None,
                "images": source.get("images") or [] if images is None else images})
    if kind:
        row["kind"] = kind
    return row


def texts_of(row):
    t = [m["text"] for m in row["messages"]] + [m["speaker"] for m in row["messages"]]
    for i in row["images"]:
        t += [x for x in (i["description"], i["text_in_image"], *(y["text"] for y in i["messages_in_image"])) if x]
    return t


def bad_text(t):
    plain = re.sub(r"\S+\.example\b", "", t)
    return bool(AGE.search(t) or PRIVATE.search(plain) or LINK.search(plain) or SECRET.search(t))


def ok_row(row):
    try:
        guard_texts(texts_of(row))
    except ValueError:
        return False
    return not any(bad_text(t) for t in texts_of(row))


def check(rows):
    ids = Counter(r["id"] for r in rows)
    assert not [i for i, n in ids.items() if n > 1], [i for i, n in ids.items() if n > 1][:5]
    guard_texts([t for r in rows for t in texts_of(r)])
    where = {}
    existing = {r["scene_id"]: r["split"] for r in load()}
    for r in rows:
        assert list(r)[:len(FIELDS)] == list(FIELDS), r["id"]
        assert ok_row(r), r["id"]
        assert [m["n"] for m in r["messages"]] == list(range(1, len(r["messages"]) + 1)) and r["target"] == len(r["messages"]), r["id"]
        assert all(1 <= n <= r["target"] for n in r["evidence"]), r["id"]
        assert all(m["reply_to"] is None or 1 <= m["reply_to"] < m["n"] for m in r["messages"]), r["id"]
        assert existing.get(r["scene_id"], r["split"]) == r["split"] and where.setdefault(r["scene_id"], r["split"]) == r["split"], r["id"]
        if r["verdict"] == "flag":
            assert r["broken_rules"] and r["target"] in r["evidence"], r["id"]
            assert set(r["broken_rules"]) <= set(all_rules(r["policy"])), r["id"]
        if r["verdict"] == "allow":
            assert not r["broken_rules"], r["id"]


def save(name, rows):
    check(rows)
    with (OUT / f"{name}.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            print(json.dumps(r, ensure_ascii=False), file=f)
    counts(name, rows)


def counts(name, rows):
    c = Counter((r["split"], r["verdict"] or "unjudged") for r in rows)
    print(name, len(rows), {f"{a}/{b}": n for (a, b), n in sorted(c.items())})
    print("  platform", dict(Counter((r["platform"], r["verdict"]) for r in rows)))
    for v in ("flag", "allow"):
        g = [r for r in rows if r["verdict"] == v]
        if g:
            print(f"  {v}: mean messages {sum(len(r['messages']) for r in g) / len(g):.1f}, mean characters {sum(len(m['text']) for r in g for m in r['messages']) / len(g):.0f}")


def twin(flag, pool, used, fits=lambda r: True, limit=1):
    """The unused allow source closest to a flag source: same split, then platform, then size."""
    size = sum(len(m["text"]) for m in flag["messages"])
    n = len(flag["messages"])
    ranked = sorted((r for r in pool if r["split"] == flag["split"] and used[r["id"]] < limit),
                    key=lambda r: (used[r["id"]], r["platform"] != flag["platform"], abs(len(r["messages"]) - n) // 3,
                                   abs(sum(len(m["text"]) for m in r["messages"]) - size) // 150, order("twin", flag["id"], r["id"])))
    for r in ranked[:400]:
        if fits(r):
            return r
    return None


def show(rows, n=20, seed=0):
    for r in Random(seed).sample(rows, min(n, len(rows))):
        print(f"--- {r['id']} [{r['verdict']} {r['broken_rules']} ev {r['evidence']}] {r['variant']}")
        rules = all_rules(r["policy"])
        if r["broken_rules"]:
            print("  rules:", {x: rules[x][:80] for x in r["broken_rules"]})
        near = set(r["evidence"]) | {r["target"], r["target"] - 1}
        changed = [m for m in r["messages"] if m["n"] in near]
        for m in changed:
            print(f"   {m['n']}. {m['speaker']}: {m['text'][:200]!r}")
        for i in r["images"]:
            if i.get("file"):
                print("   IMG:", i["description"], "|", i["text_in_image"])
