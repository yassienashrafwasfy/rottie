"""Build teacher replies from the exported assessment fixtures."""

import json

from fake_g4_server import review_answer
from offline import verdict


def teacher_answer(assessment):
    return {**{key: value for key, value in assessment.items()
               if key not in {"violation", "needs_human_review"}},
            "verdict": verdict(assessment)}


def synthetic_review(messages, **options):
    return json.dumps(review_answer(options["response_format"]["schema"]["properties"]))
