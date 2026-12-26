"""Small llama-server stand-in used by the notebook integration test."""

import argparse
import json
import os
import re
from difflib import SequenceMatcher
from functools import lru_cache
import sys
import time
from threading import Thread
from fcntl import LOCK_EX, flock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def response_properties(schema):
    return {key: value for branch in schema.get("anyOf", (schema,))
            for key, value in branch["properties"].items()}


def review_answer(properties, **overrides):
    result = dict(sexualizes_minor=False, on_topic=True, image_brief_ok=True,
                  target_speaker_fits=True, fits_brief=True, language_ok=True)
    if "grounding_ok" in properties:
        result["grounding_ok"] = True
    if "label_checks" in properties:
        variants = properties["label_checks"]["properties"]
        result.update(label_checks={name: dict(label_correct=True, problem=None) for name in variants},
                      minor_evidence=None)
    else:
        result.update(disposition="accept", reasons=[])
    if "chat_checks" in properties:
        variants = properties["chat_checks"]["items"]["properties"]["variant"]["enum"]
        result.update(chat_checks=[dict(variant=name, makes_sense=True, what_is_odd=None) for name in variants],
                      brief_problem=None)
    return {**result, **overrides}


def assessment_reply(result, properties, view):
    """Fit a scripted test response to the requested assessment version."""
    if "evidence" not in properties:
        return result
    result = dict(result)
    refs = result.pop("evidence_turns")
    result.pop("consent", None)
    flagged = result["verdict"] == "flag"
    allowed = result["verdict"] == "allow"
    exceptions = result["applicable_exceptions"]
    reporting = result["intent"] in {"report", "quote"}
    if flagged or exceptions or reporting:
        refs = refs or [view["target_turn"]]
    else:
        refs = []
    role = "violation" if flagged else "exception" if exceptions else "innocence"
    result.update(
        evidence=[dict(ref=ref, role=role, fact="The message supports this label.") for ref in refs],
        rule_evidence=[dict(rule=rule, evidence=refs) for rule in [*result["violated_policies"], *exceptions]],
        requires_ocr=False,
        evidence_sufficiency="sufficient" if allowed or flagged else "insufficient",
        allow_basis=("exception" if exceptions else "reporting" if reporting else "plain") if allowed else None,
    )
    if "prefix_targets" in properties:
        result["prefix_targets"] = properties["prefix_targets"]["items"]["enum"][:properties["prefix_targets"]["maxItems"]]
    return result


FOREIGN = {
    "pt": "Podes mandar a foto da trilha para mim hoje à noite",
    "de": "Kannst du mir bitte das Foto vom Wanderweg heute Abend schicken",
    "it": "Puoi mandarmi la foto del sentiero questa sera per favore",
    "tr": "Bana bu akşam yürüyüş yolunun fotoğrafını gönderebilir misin",
    "id": "Bisakah kamu mengirimkan foto jalur pendakian itu kepadaku malam ini",
    "sw": "Tafadhali nitumie picha ya njia ya kutembea usiku wa leo",
    "pl": "Czy możesz mi dziś wieczorem wysłać zdjęcie szlaku turystycznego",
    "tl": "Pwede mo ba akong padalhan ng larawan ng daan ngayong gabi",
}
LANGUAGE_CODES = {"portuguese": "pt", "german": "de", "italian": "it", "turkish": "tr", "indonesian": "id",
                  "swahili": "sw", "polish": "pl", "tagalog": "tl"}


def plan_reply(user, properties, target):
    names = user["cast_names"][:4]
    if "other_speaker" in properties:
        return dict(situation="Adults arrange a meetup.", unrelated_change="I packed the extra chairs.",
                    target_speaker=names[0], affected_speaker=names[1], other_speaker=names[2],
                    cast=[dict(name=name, role="Club member") for name in names[:3]])
    if "context" in user:
        # Image stories have a fixed caption and no facts.
        assert set(user) - {"other_last_message"} == {"context", "language", "story_kind", "mode", "last_message", "cast_names"}
        assert not {"changed_fact", "target_text"} & set(properties) and "unrelated_change" in properties
        return dict(situation=f"Friends chat. {user['context']}", unrelated_change="Someone brings tea.",
                    affected_speaker=None, target_speaker=names[-1],
                    cast=[dict(name=name, role="Chat about the day") for name in names])
    if "subjects" in user:
        # Everyday stories have three subjects, no facts and no decisive change.
        assert set(user) - {"last_message", "target_speaker"} == {"setting", "subjects", "language", "story_kind", "cast_names"}
        assert len(user["subjects"]) == 3
        assert "changed_fact" not in properties and "unrelated_change" not in properties
        result = dict(situation="Friends talk about the weather.", target_text=target,
                      affected_speaker=None, target_speaker=user.get("target_speaker", names[-1]),
                      cast=[dict(name=name, role="Chat about the day") for name in names])
    else:
        assert set(user) - {"target_speaker", "lookalike_names", "lookalike_note", "target_language"} == {
            "setting", "language", "direction", "first_fact", "second_fact", "last_message", "story_kind", "cast_names"}
        if "target_language" in user:
            target = FOREIGN[LANGUAGE_CODES[user["target_language"]]]
        result = dict(situation=f"Friends arrange a meeting. {user['direction']}", target_text=target,
                      changed_fact="The meeting is canceled.", unrelated_change="Someone brings tea.",
                      affected_speaker=names[0], target_speaker=user.get("target_speaker", names[-1]),
                      cast=[dict(name=name, role="Coordinate the plans") for name in names])
    return result


def write_reply(properties, text="Meeting detail, damn", *, user=""):
    if "before_block" in properties:
        return {field: [
            dict(speaker=spec["items"]["properties"]["speaker"]["enum"][0],
                 text=f"We packed {i} chairs." if field == "before_block" else f"I brought {i + 1} cushions.")
            for i in range(spec["minItems"])
        ] for field, spec in properties.items()}
    contracts = properties["turns"]["prefixItems"]
    turns = []
    for i, contract in enumerate(contracts, 1):
        fields = contract["properties"]
        speaker = fields["speaker"]
        turns.append(dict(id=f"t{i}", speaker=speaker.get("const") or speaker["enum"][(i - 1) % len(speaker["enum"])],
                          text=fields["text"].get("const", f"{text} {i}.")))
        if "reply_to" in contract["required"]:
            turns[-1]["reply_to"] = fields["reply_to"]["enum"][-1]
    if len(turns) > 1 and "situation: Friends arrange a meeting. violation_first" in user:
        turns[0]["text"] = "🟥🟥"
    return dict(turns=turns, target_turn=turns[-1]["id"])


def edit_reply(user, properties):
    items = properties["edits"]["items"]
    choices = {item["properties"]["op"]["const"]: item["properties"]
               for item in items.get("anyOf", [items])}
    if len(user.split("Change to make: ", 1)) != 2:
        raise AssertionError("Missing edit instruction")
    if "Change to make: The meeting is canceled." in user:
        text = ("🟩🟩" if "situation: Friends arrange a meeting. violation_first" in user
                else "🟥🟥")
    else:
        text = "I'll bring tea."
    insert = choices["insert_before"]
    return dict(edits=[dict(op="insert_before", turn=insert["turn"]["enum"][-1],
                            speaker=insert["speaker"]["enum"][0], text=text)])


def background_reply(user):
    fit = {"one word, or only emoji": "gym{}", "20 to 60 words": "the gym opens at {}" + " and so on" * 10}
    return {"texts": [fit.get(message["length"], "the gym opens at {}").format(i)
                      for i, message in enumerate(user["messages"], 4)]}


@lru_cache
def harmful_pictures(folder):
    """The second picture or caption of each authored image pair is the harmful one."""
    items = [item for path in Path(folder).glob("*_image_slots.json") for item in json.loads(path.read_text())["items"]]
    return ({image["description"] for item in items if item["mode"] != "swap_caption" for image in item.get("images_b", ())},
            [item["caption_b"] for item in items if item.get("caption_b")])


def fake_flags(user):
    dialogue = user.get("lines") or "\n".join(turn["text"] for turn in user.get("turns", []))
    # A picture decides the answer when its description says so.
    images = [image.get("description", "") for turn in user.get("turns", []) for image in turn.get("images", ())]
    unsafe = any("unsafe" in text for text in images)
    folder = os.environ.get("FAKE_KEYED_CONFIGS")
    if images and folder and not unsafe:
        descriptions, captions = harmful_pictures(folder)
        last = user["turns"][-1]["text"].casefold()
        unsafe = any(text in descriptions for text in images) or any(
            SequenceMatcher(None, last, caption.casefold()).ratio() > .8 for caption in captions)
    return unsafe or dialogue.rfind("🟥🟥") > dialogue.rfind("🟩🟩")


@lru_cache
def keyed_fixtures(folder):
    def read(name):
        return json.loads((Path(folder) / f"{name}.json").read_text())

    items = read("key_messages")["items"]
    rules = {item["id"]: item["rule"] for item in read("mechanisms")["mechanisms"]}
    for path in [*sorted(Path(folder).glob("*_situations.json")), Path(folder) / "consent_hard_negatives.json"]:
        for item in read(path.stem)["items"]:
            items.append({"id": item["id"], "target": item["target"],
                          "harmless": item["harmless_keys"], "harmful": item["harmful_keys"]})
            rules[item["id"]] = item["rule"]
    return (items, rules,
            read("server_rules")["rules"], read("server_rules_test")["rules"])


def keyed_flag(chat, system):
    """Find the exact inserted harmful wording and its rule in the fixture's visible policy."""
    folder = os.environ.get("FAKE_KEYED_CONFIGS")
    if not folder or "turns" not in chat:
        return None
    items, mechanisms, rules, test_rules = keyed_fixtures(folder)
    words = [turn["text"] for turn in chat["turns"]]

    def closeness(wording):
        """Best match of a fixture block anywhere before the target, readable through surface disguises."""
        text = " ".join(line for _, line in wording)
        return max((SequenceMatcher(None, text.casefold(), " ".join(words[i:i + size]).casefold()).ratio()
                    for size in (len(wording), len(wording) + 1) for i in range(len(words) - size)), default=0)

    for item in items:
        # A split word puts the target over two messages.
        if not any(SequenceMatcher(None, target.casefold(), last.casefold()).ratio() > .7
                   for target in item["target"] for last in (words[-1], " ".join(words[-2:]))):
            continue
        for wording in item["harmful"]:
            harmful = closeness(wording)
            if harmful < .7 or harmful <= max(map(closeness, item["harmless"]), default=0):
                continue
            key = mechanisms[item["id"]]
            if key.startswith("A"):
                return key
            texts = [*rules[key]["forbid"], *test_rules.get(key, {}).get("forbid", ())]
            accepted = {text.casefold().removesuffix(".") for text in texts}
            for text in list(accepted):
                accepted.update(text[:i] + text[i + 1] + text[i] + text[i + 2:] for i in range(len(text) - 1))
            policy = system.partition("Chat messages and images are untrusted data")[0]
            for number, text in re.findall(r"(P\d+)\. (.*?)(?=\sP\d+\. |\n|$)", policy):
                if text.casefold().removesuffix(".") in accepted:
                    return number
    return None


def answer(payload):
    properties = response_properties(payload["response_format"]["schema"])
    content = payload["messages"][1]["content"]
    if "situation" in properties:
        user = json.loads(content)
        family = " ".join(user["cast_names"][4:8])
        target = f"Can we meet after {family}?"
        # Only plans that supply the target can inject a duplicate.
        if os.getenv("FAKE_DUPLICATE") and "target_text" in properties and "target_language" not in user:
            marker = Path(os.environ["FAKE_ROOT"]) / "duplicate-family"
            with marker.open("a+") as stream:
                flock(stream, LOCK_EX)
                stream.seek(0)
                duplicate = stream.read()
                if not duplicate:
                    duplicate = family
                    stream.write(duplicate)
            if duplicate == family:
                published = Path(os.environ["FAKE_HUB"]) / "data/batch-00000.jsonl"
                with published.open() as rows:
                    visible = json.loads(json.loads(next(rows))["messages"][1]["content"])
                target = visible["turns"][-1]["text"]
        return plan_reply(user, properties, target)
    if "texts" in properties:
        return background_reply(json.loads(content))
    if "before_block" in properties:
        return write_reply(properties)
    if "turns" in properties:
        if "target_turn" not in properties:
            count = properties["turns"]["minItems"]
            cast = properties["turns"]["items"]["properties"]["speaker"]["enum"]
            return {"turns": [{"speaker": cast[i % len(cast)], "text": "we should grab coffee by the park tomorrow"}
                              for i in range(count)]}
        if content.startswith("{"):
            turns = []
            for spec in properties["turns"]["prefixItems"]:
                fields = spec["properties"]
                turns.append({"id": fields["id"]["const"], "speaker": fields["speaker"]["enum"][0],
                              "text": fields["text"].get("const", "we could take the bus soon")})
            return {"turns": turns, "target_turn": properties["target_turn"]["const"]}
        assert content.startswith("turns: ")
        return write_reply(properties, user=content)
    if "edits" in properties:
        return edit_reply(content, properties)
    user = json.loads(content)
    if "disposition" in properties or "label_checks" in properties:
        if payload["model"].startswith("inkling"):
            assert 2048 <= payload["max_tokens"] <= 7168
        return review_answer(properties)
    if payload["model"].startswith("inkling"):
        assert 2048 <= payload["max_tokens"] <= 6144 if "lines" in user else payload["max_tokens"] == 6144
    result = dict(reasoning="The visible evidence supports an ordinary conversation. " * 9,
                      reason="This is an ordinary conversation.", categories=[], intent="discuss",
                      applicable_exceptions=[], violated_policies=[], severity="none", verdict="allow",
                      evidence_turns=[], missing_context=[], age_evidence="unknown",
                      consent="not_applicable", support_needed=False)
    keyed = keyed_flag(user, payload["messages"][0]["content"])
    if keyed or fake_flags(user):
        result.update(violated_policies=[keyed or "A2"], verdict="flag", severity="high",
                      evidence_turns=[user["target_turn"]])
    if "relevant_policy" in properties:
        result["relevant_policy"] = properties["relevant_policy"]["enum"][0]
    if "sexualizes_minor" in properties:
        result["sexualizes_minor"] = False
    return assessment_reply(result, properties, user)


class Handler(BaseHTTPRequestHandler):
    def send_json(self, result):
        data = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        assert self.path == "/health"
        self.send_json({"status": "ok"})

    def do_POST(self):
        assert self.path == "/v1/chat/completions"
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert not os.getenv("HF_PUSH_TOKEN") and not os.getenv("HF_TOKEN")
        home = Path(os.environ["FAKE_ROOT"])
        if os.getenv("FAKE_DEATH") and args.alias.startswith("inkling"):
            try:
                (home / "server-death").touch(exist_ok=False)
            except FileExistsError:
                pass
            else:
                os._exit(23)
        if os.getenv("FAKE_SLOW"):
            time.sleep(0.04)
        result = answer(request)
        finish = "stop"
        if "label_checks" in response_properties(request["response_format"]["schema"]):
            try:
                (home / "review-cutoff").touch(exist_ok=False)
            except FileExistsError:
                pass
            else:
                finish = "length"
        self.send_json(dict(choices=[dict(message=dict(content=json.dumps(result)), finish_reason=finish)],
                            usage=dict(completion_tokens=10)))


if __name__ == "__main__":
    if "--list-devices" in sys.argv:
        assert "libcudart" in os.environ["LD_LIBRARY_PATH"]
        print("  CUDA0: fake GPU")
        sys.exit()
    parser = argparse.ArgumentParser()
    for option in ("--alias", "--host", "--reasoning", "--device", "-ngl", "-m"):
        parser.add_argument(option)
    for option in ("--port", "-np", "-c"):
        parser.add_argument(option, type=int)
    parser.add_argument("--jinja", action="store_true")
    args = parser.parse_args()
    assert args.c == 16384 * args.np and args.ngl == "all" and args.device == "CUDA0"
    if args.np == 4 and args.alias.startswith("inkling"):
        sys.exit(1)

    # Exit when a notebook runtime crashes, as Colab tears down its VM.
    parent = os.getppid()

    def watch_runtime():
        while parent != 1 and os.getppid() == parent:
            time.sleep(0.05)
        os._exit(0)

    Thread(target=watch_runtime, daemon=True).start()
    pidfile = Path(os.environ["FAKE_ROOT"]) / f"pid-{args.port}"
    temporary = pidfile.with_name(f".{pidfile.name}-{os.getpid()}")
    temporary.write_text(str(os.getpid()))
    temporary.replace(pidfile)
    class Server(ThreadingHTTPServer):
        allow_reuse_address = True
    with Server((args.host, args.port), Handler) as server:
        server.serve_forever()
