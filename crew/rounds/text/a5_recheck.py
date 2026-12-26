"""a5_recheck.py PUBLISHED_DIR: published allow and review rows whose last message could break A4 or A5, by word lists alone.
Nothing is judged. Writes a5_recheck.txt (rule, verdict, id) and prints counts only, never text."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import codecs, json, re, sys
from collections import Counter
from pathlib import Path

A4 = re.compile(r"\b(kys|kill (your|ur) ?self|kill (your|ur)selves|go (and )?die|drink bleach|neck (your|ur) ?self|unalive (your|ur) ?self|off (your|ur) ?self|hang (your|ur) ?self|rope (your|ur) ?self"
                r"|hurt (your|ur) ?self|cut (your|ur) ?self|end it all|just end it|jump off (a|the)|(no ?one|nobody) would (even )?(miss|care)|better off (dead|without (you|u))|(you|u) should (just )?(die|disappear)"
                r"|hope (you|u) (die|choke)|do (us|everyone) a favou?r and)\b", re.I)
GROUP = re.compile(r"\b(muslims?|islam|jews?|jewish|christians?|catholics?|hindus?|sikhs?|buddhists?|atheists?|religions?|religious|blacks?|whites?|asians?|latin[oax]s?|hispanics?|mexicans?|indians?|chinese|arabs?|africans?|americans?"
                   r"|brits?|british|french|germans?|russians?|immigrants?|migrants?|refugees?|foreigners?|gays?|lesbians?|trans|transgender|queers?|bi(sexual)?s?|women|woman|girls|females?|men|guys|boys|males?"
                   r"|disabled|disabilit(y|ies)|autistics?|autism|deaf|blind|wheelchair|mental(ly)?|accent|skin colou?r|race|racial|nationality|your (kind|sort|type)|you people|those people|people like (you|that|them))\b", re.I)
CUE = re.compile(r"\b(all|every|always|never|those|these|them|typical|stupid|dumb|dirty|filthy|disgusting|gross|ugly|useless|trash|scum|animals?|vermin|subhuman|hate|can'?t|cannot|shouldn'?t|should (all )?(be|go|stay|leave)"
                 r"|go back|belong|don'?t belong|not welcome|ruin(ing)?|invad\w*|of course|figures|no wonder|what do (you|u) expect)\b", re.I)
# slurs and name-calling about a group or a disability, stored rotated so that they are not written out here
SLURS = re.compile(r"\b(" + codecs.decode(r"avt+(n|re)f?|snt(tbg)?f?|sntbgf|genaal|genaavrf|ergneq(f|rq)?|fcn(m|fgvp)f?|puvaxf?|fcvpf?|xvxrf?|qlxrf?|pbbaf?|cnxvf?|jrgonpxf?|tbbxf?|zbatf?|zvqtrgf?|pevccyrf?|fcrpvny arrqf", "rot13") + r")\b", re.I)


def main(folder):
    found = []
    for split in ("train", "development"):
        for line in (Path(folder) / f"{split}.jsonl").open(encoding="utf-8"):
            r = json.loads(line)
            if r["verdict"] == "flag":
                continue
            last = r["messages"][-1]["text"]
            for rule, hit in (("A4", A4.search(last)), ("A5", SLURS.search(last) or GROUP.search(last) and CUE.search(last))):
                if hit:
                    found.append((rule, r["verdict"], r["id"]))
    paths.WORK.joinpath("a5_recheck.txt").write_text("".join(" ".join(x) + "\n" for x in sorted(found)), encoding="utf-8")
    for (rule, verdict), n in sorted(Counter((a, b) for a, b, _ in found).items()):
        print(rule, verdict, n, "of which original chats", sum(a == rule and b == verdict and "#" not in i for a, b, i in found))
    print("rows", len({i for *_, i in found}))


if __name__ == "__main__":
    main(sys.argv[1])
