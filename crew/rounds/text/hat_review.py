"""review.py for HAT1: the other-rules and vague-rule copies exist only for the harmful version (python hat_review.py blind|score HAT1).

review.py would give every version both copies and call every vague one "review", also the harmless chat. Unjudged copies never
reach collect.py, so export needs no change.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import sys
import review

every = review.cases


def cases(wave):
    for case in every(wave):
        _, version, policy = case["id"].split("/")
        if policy == "main" or version == "bad":
            yield case


review.cases = cases
{"blind": review.blind, "score": review.score}[sys.argv[1]](sys.argv[2])
