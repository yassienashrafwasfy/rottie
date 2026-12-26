"""Optional production inference settings."""

import json
from dataclasses import dataclass
from pathlib import Path

INFERENCE = json.loads(Path(__file__).with_name("configs").joinpath("inference.json").read_text())

LLAMA_THINKING_ALLOWANCE = 4096


@dataclass(frozen=True)
class TeacherReply:
    content: str
    finish_reason: str | None = None
    completion_tokens: int = 0
    prompt_tokens: int = 0
    reasoning: str | None = None
    raw_content: str | None = None

    @classmethod
    def from_response(cls, response):
        choice = response["choices"][0]
        message = choice["message"]
        return cls(message.get("content") or "", choice.get("finish_reason"),
                   (response.get("usage") or {}).get("completion_tokens") or 0,
                   (response.get("usage") or {}).get("prompt_tokens") or 0,
                   message.get("reasoning_content") or message.get("reasoning"))


def model_options(model):
    name = (model or "").rsplit("/", 1)[-1].lower()
    models = INFERENCE["models"]
    return models.get(name, models.get(name.split("-", 1)[0], {}))


def draft_args(model):
    draft = model_options(model).get("draft")
    if not draft:
        return []
    kind, limit = draft["type"], draft["max_tokens"]
    if kind not in {"draft-mtp", "draft-dspark"} or type(limit) is not int or limit < 1:
        raise ValueError(f"Invalid draft configuration for {model}")
    args = ["--spec-type", kind, "--spec-draft-n-max", str(limit)]
    if kind == "draft-dspark":
        args += ["-md", draft["model_path"]]
    return args
