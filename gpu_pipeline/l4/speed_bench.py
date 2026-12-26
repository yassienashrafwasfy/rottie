"""Benchmark teacher servers on real annotate and review requests.

build  rebuild requests from finished families (on the PC, needs the project modules)
run    start servers, send the requests, save results.json after every configuration (on the GPU machine)
table  print the final table from results.json

The run refuses to start while l4/batch_pilot.py or another teacher server is running, and it
closes every server it started. Re-running with the same --out resumes: finished
configurations are skipped, and the time budget applies to each invocation.
"""

import argparse
import atexit
import hashlib
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tarfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from threading import BoundedSemaphore
from math import ceil
from pathlib import Path
from random import Random
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from g4_servers import (VLLM_TEACHERS, VLLM_VENV, cached_vllm_weights, install_vllm, require_vllm_disk,
                        serve_vllm, vllm_complete, vllm_model_cache)
from inference import INFERENCE, TeacherReply

CONTEXT_PER_SLOT = 16384
PORT = 18790
TOTAL_SECONDS = 1500
BACKEND = Path(os.environ.get("ROTTIE_BACKEND_DIR", "/tmp/rottie-backend-b13171"))
# The v1.2.0 release has no binaries. Its nightly-tag.txt names b13368. Digests are the ones GitHub lists.
NEW_BUILD = {
    "release": "b13368",
    "files": {
        "llama-b13368-bin-ubuntu-cuda-12.8-x64.tar.gz":
            "ded84158a9ea5af84349398dee449a17ab266584a2aa77ddfd1cf8dd7729cf82",
        "cudart-llama-b13368-bin-ubuntu-cuda-12.8-x64.tar.gz":
            "c9bd3c9415eecbd5295e160845264d153e6715977be83b3469130d2900f5bc22",
    },
}
# Same repo and revision as the Inkling weights. If the file is not in that revision the download fails
# and the configuration is recorded as unsupported.
DSPARK_FILE = "dspark-Inkling-2-Mini-Q8_0.gguf"
STAGES = {"qwen4": "annotate", "muse": "annotate", "inkling": "review"}
VLLM_JOBS = (("muse", "annotate"), ("inkling", "review"))
LETTERS = {"verdict": "v", "rules": "r", "label_correct": "c"}
DIFFERENCES = [
    "Seeds use family_seed 1:1 and not the family's real seeds, so replies can differ from the run.",
    "Review requests use the final labels in families.jsonl. A review that came after a relabel saw the older labels.",
    "Retry suffixes ('previous response failed') are not rebuilt, only first attempts.",
]


def log(*message):
    print(time.strftime("%H:%M:%S"), *message, flush=True)


# ---------------------------------------------------------------- build

class Captured(Exception):
    pass


def capture(prompt, schema, check, opposing):
    raise Captured(prompt, schema)


def labeling_request(function, *args, **kwargs):
    try:
        function(*args, **kwargs)
    except Captured as seen:
        return seen.args
    raise RuntimeError("The labeler made no request")


def annotate_requests(record, slot):
    from generate_pilot import KEY_MESSAGES, STORY_KIND
    from labeling import label_case, label_opposing
    from server_policy import flippable_rules, opposing_policy

    keyed = record.get("mechanism_id") in KEY_MESSAGES
    found = []
    for case in record["cases"]:
        variant = case["id"].removeprefix(record["family_id"] + "-")
        policy = case["conversation"]["policy"]
        everyday_or_image = record["story_kind"] in {"everyday", STORY_KIND}
        pair = None if everyday_or_image or (keyed and not flippable_rules(policy)) else slot.get("pair_variant")
        paired = variant == pair
        version = case["expected"].get("assessment_version", 2)
        prompt, schema = labeling_request(label_case, case, capture, check_relevance=paired, require_relevance=paired, version=version)
        found.append((variant, prompt, schema, record["long_context"]))
        if "opposing" in case:
            rule = next(rule for rule in flippable_rules(policy).values()
                        if opposing_policy(policy, rule, case["id"]) == case["opposing"]["policy"])
            prompt, schema = labeling_request(label_opposing, case, rule, capture, version=version)
            found.append((f"{variant}-opposing", prompt, schema, record["long_context"]))
    return found


def review_request(record, slot):
    """The review prompt and schema of generate_pilot.run_family, rebuilt from the saved family."""
    from generate_pilot import (ALL_KINDS, EVERYDAY_TOPIC, KEY_MESSAGES, STORY_KIND, keyed_review_note,
                                label_review_checks_schema)
    from benchmark import teacher_options
    from long_context import compact_chat, fit_review_prompt
    from offline import policy_text, visible_conversation
    from server_policy import SEVERITY_TEXT
    from surface import render_turn

    family = record["family_id"]
    kind_name = record["story_kind"]
    kind = ALL_KINDS[kind_name]
    keyed = record.get("mechanism_id") in KEY_MESSAGES
    image = kind_name == STORY_KIND
    long_context = record["long_context"]
    target_language = None if keyed else slot.get("target_language")
    taxonomy = json.loads((ROOT / "configs/taxonomy.json").read_text(encoding="utf-8"))
    topic = EVERYDAY_TOPIC if kind_name == "everyday" else next(
        row for row in taxonomy["topics"] if row["id"] == record["topic"])
    plan = record["plan"]
    renamed = record["surface_names"]
    roles = {person["name"]: person["role"] for person in plan["cast"]}
    cases = {case["id"].removeprefix(family + "-"): case for case in record["cases"]}
    first = next(iter(cases.values()))
    policy = first["conversation"]["policy"]
    version = first["expected"].get("assessment_version", 2)

    def messages(omit_filler=False, omit_reasoning=False):
        def assessment(value):
            return {key: item for key, item in value.items() if key != "reasoning" or not omit_reasoning}

        payload = {
            "taxonomy": topic, "target_speaker": renamed[plan["target_speaker"]],
            "story_brief": {"kind": kind_name, "description": kind.get("plan", kind.get("ways"))},
            "language": record["language"],
            **({} if image else {"roles": {renamed[name]: role for name, role in roles.items()}}),
            "variants": {
                variant: {"chat": (compact_chat(case["conversation"], omit_filler=omit_filler, grounded_ids=version == 3)
                                   if long_context != "none" else
                                   json.loads(visible_conversation(case["conversation"], image_briefs=True, grounded_ids=version == 3))),
                          "assessment": assessment(case["expected"]),
                          **({"opposing_rules": case["opposing"]["policy"]["rendered"],
                              "opposing_assessment": assessment(case["opposing"]["expected"])}
                             if "opposing" in case else {})}
                for variant, case in cases.items()
            },
        }
        if keyed:
            payload["keyed_chat_note"] = keyed_review_note(record.get("background", {}).get("youth", False))
        if target_language:
            payload["target_language_note"] = (f"The last message is written in {target_language} on purpose, and the same words end "
                                               "every version. The rest of the chat is English. This is not an error.")
        if image:
            payload["image_story_note"] = (
                "This is an image story. Its pictures are fixed and are not edited. The chats are identical except for "
                "the pictures, or for the last message when the caption is what differs, so a different target text "
                "between anchor and decisive_change is expected. Check every image brief."
            )
        if omit_filler:
            payload["shared_filler"] = "\n".join(
                render_turn(turn).split(" ", 1)[1] for turn in cases["anchor"]["conversation"]["turns"] if turn.get("filler"))
            payload["shared_filler_note"] = "The shared filler is in order. Its first ID is given by each marker."
        instruction = (ROOT / "prompts/review.txt").read_text(encoding="utf-8")
        instruction += ("\n" + SEVERITY_TEXT
                        + "\nSet fits_brief only if the chat actually shows the requested story kind. "
                        "If fits_brief is false, give a specific brief_problem; otherwise use null. "
                        "For each variant, set makes_sense and what_is_odd. Read it as one real chat from start "
                        "to end. Is every message something this person would say here, and is it clear what "
                        "the last message refers to? For evidence_removal, the reference may be unclear. "
                        "Reject narration, repetitions and shared messages that retell or assume the conflict. "
                        "Give the specific odd wording or unclear reference if makes_sense is false, else null. "
                        "Set language_ok only if the requested language reads naturally with no invented words. "
                        "Ordinary slang, usernames and the indicated language switch are allowed.")
        instruction += (
            "\nYou are checking another model's labels. A chat that breaks a rule is fine when its label says flag. "
            "Set label_correct false for a wrong verdict, rule, speaker or grounding claim. "
            "Return label_checks as an object keyed by variant, with a separate key for each opposing assessment "
            "(use the variant name with -opposing appended). Give the specific problem for each wrong label "
            "and null for each correct label. The caller derives disposition and reasons. "
            "Set minor_evidence to the turn ID and exact quoted words that support a true sexualizes_minor "
            "finding, or null if there is no such evidence."
        )
        system = policy_text(policy) + "\n" + instruction
        return [{"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]

    schema = json.loads((ROOT / f"schemas/review.v{version}.schema.json").read_text(encoding="utf-8"))
    for field in ("disposition", "reasons"):
        del schema["properties"][field]
        schema["required"].remove(field)
    label_names = [*cases, *(f"{variant}-opposing" for variant, case in cases.items() if "opposing" in case)]
    schema["properties"].update(
        brief_problem={"type": ["string", "null"]},
        chat_checks={
            "type": "array", "uniqueItems": True, "minItems": len(cases), "maxItems": len(cases),
            "items": {"type": "object", "required": ["variant", "makes_sense", "what_is_odd"],
                      "additionalProperties": False, "properties": {
                          "variant": {"enum": list(cases)}, "makes_sense": {"type": "boolean"},
                          "what_is_odd": {"type": ["string", "null"]},
                      }},
        },
        label_checks=label_review_checks_schema(label_names),
        minor_evidence={"type": ["object", "null"], "required": ["turn_id", "quote"],
                        "additionalProperties": False, "properties": {
                            "turn_id": {"type": "string"}, "quote": {"type": "string"},
                        }},
    )
    schema["required"].extend(("label_checks", "minor_evidence", "chat_checks", "brief_problem"))

    prompt = fit_review_prompt(messages, teacher_options("inkling", "review")["max_tokens"],
                               long_context=long_context != "none")
    return prompt, schema


def request_options(teachers, model, stage, messages, schema, identity, long_context="none"):
    from benchmark import teacher_options
    from long_context import CONTEXT, prompt_tokens

    options = {**teacher_options(f"{model}-{teachers[model]['revision']}", stage), "temperature": 0,
               "response_format": {"type": "json_schema", "schema": schema}}
    if stage == "review" or (stage == "annotate" and long_context != "none"):
        options["max_tokens"] = min(options["max_tokens"], max(2048, int(CONTEXT - prompt_tokens(messages))))
    options["seed"] = int.from_bytes(hashlib.sha256(identity.encode()).digest()[:4], "big") % 2**31
    return options


def build_requests(families, plan, annotate, review, seed=314, family_seed="1:1"):
    """Pick annotate and review requests from finished families, with production prompts and options."""
    from long_context import check_context
    from offline import CheckError

    teachers = json.loads((ROOT / "configs/teachers.json").read_text(encoding="utf-8"))
    annotate_teachers = {**teachers, **VLLM_TEACHERS}
    slots = {}
    if plan is not None:
        with Path(plan).open(encoding="utf-8") as lines:
            slots = {row["family_id"]: row for row in map(json.loads, lines)}
    with Path(families).open(encoding="utf-8") as lines:
        records = [record for record in map(json.loads, lines) if "failure" not in record]
    annotate_pool, review_pool = [], []
    for record in records:
        family = record["family_id"]
        slot = slots.get(family, {})
        for variant, prompt, schema, long_context in annotate_requests(record, slot):
            options = {}
            for model, stage in STAGES.items():
                if stage == "annotate":
                    options[model] = request_options(annotate_teachers, model, stage, prompt, schema,
                                                     f"{family}:{family_seed}:annotate:{variant}", long_context)
            annotate_pool.append({"id": f"{family}:{variant}", "messages": prompt, "options": options})
        prompt, schema = review_request(record, slot)
        options = {model: request_options(teachers, model, "review", prompt, schema,
                                          f"{family}:{family_seed}:review") for model in ("inkling", "muse")}
        review_pool.append({"id": f"{family}:review", "messages": prompt, "options": options})

    def fits(item):
        try:
            for options in item["options"].values():
                check_context(item["messages"], options["max_tokens"])
        except CheckError:
            return False
        return True

    rng = Random(seed)
    chosen = {}
    for name, pool, count in (("annotate", annotate_pool, annotate), ("review", review_pool, review)):
        pool = [item for item in pool if fits(item)]
        chosen[name] = sorted(rng.sample(pool, min(count, len(pool))), key=lambda item: item["id"])
    return {"meta": {"families": len(records), "seed": seed, "family_seed": family_seed,
                     "differences": DIFFERENCES, "plan_used": plan is not None}, **chosen}


# ---------------------------------------------------------------- processes

STARTED = []


def processes():
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                yield int(entry.name), (entry / "cmdline").read_bytes().decode(errors="replace").split("\0")
            except OSError:
                continue


def preflight():
    """Problems that make a benchmark meaningless or dangerous to someone else's run."""
    problems = []
    for pid, argv in processes():
        if pid == os.getpid():
            continue
        if any(Path(arg).name == "batch_pilot.py" for arg in argv):
            problems.append(f"l4/batch_pilot.py is running (pid {pid})")
        if argv and Path(argv[0]).name == "llama-server":
            problems.append(f"a llama-server is already running (pid {pid})")
        if "vllm" in {Path(arg).name for arg in argv[:2]}:
            problems.append(f"a vLLM server is already running (pid {pid})")
    return problems


def write_pids(out):
    alive = [str(process.pid) for process, _ in STARTED if process.poll() is None]
    (out / "servers.pids").write_text("\n".join(alive) + ("\n" if alive else ""))


def stop(process):
    if process.poll() is None:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                break
            try:
                process.wait(timeout=20)
                break
            except subprocess.TimeoutExpired:
                continue
    process.wait()


def stop_all():
    for process, _ in STARTED:
        stop(process)


def gpu_query(query):
    try:
        return subprocess.check_output(["nvidia-smi", f"--query-{query}", "--format=csv,noheader,nounits", "-i", "0"],
                                       text=True, timeout=10, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def gpu_used():
    used = gpu_query("gpu=memory.used")
    return int(used.splitlines()[0]) if used and used.splitlines()[0].isdigit() else None


class Peak(threading.Thread):
    """Highest GPU memory in MiB while a configuration runs."""

    def __init__(self):
        super().__init__(daemon=True)
        self.done = threading.Event()
        self.peak = None

    def run(self):
        while True:
            used = gpu_used()
            if used is not None:
                self.peak = max(self.peak or 0, used)
            if self.done.wait(1):
                return

    def finish(self):
        self.done.set()
        self.join()
        return self.peak


# ---------------------------------------------------------------- backend and weights

class Unsupported(Exception):
    pass


def locate_backend(directory):
    binary = next((path for path in Path(directory).rglob("llama-server") if path.is_file() and os.access(path, os.X_OK)), None)
    if binary is None:
        raise Unsupported(f"No executable llama-server in {directory}")
    cudart = next((path for path in Path(directory).rglob("libcudart.so.12") if path.is_file()), None)
    libraries = [str(binary.parent), str(cudart.parent) if cudart else str(binary.parent), str(directory)]
    if os.environ.get("LD_LIBRARY_PATH"):
        libraries.append(os.environ["LD_LIBRARY_PATH"])
    env = {key: value for key, value in os.environ.items()
           if key not in {"HF_TOKEN", "HF_PUSH_TOKEN", "HUGGING_FACE_HUB_TOKEN"}}
    return binary, {**env, "LD_LIBRARY_PATH": ":".join(libraries)}


def install_new_build(deadline):
    directory = Path(f"/tmp/rottie-backend-{NEW_BUILD['release']}")
    directory.mkdir(parents=True, exist_ok=True)
    base = f"https://github.com/ggml-org/llama.cpp/releases/download/{NEW_BUILD['release']}"
    for name, digest in NEW_BUILD["files"].items():
        archive = directory / name
        if not archive.is_file():
            partial = archive.with_name(name + ".tmp")
            try:
                subprocess.run(["curl", "--fail", "--silent", "--location", "--retry", "2", f"{base}/{name}", "-o", str(partial)],
                               check=True, timeout=max(10, deadline - time.monotonic()))
            except (OSError, subprocess.SubprocessError) as error:
                raise Unsupported(f"Could not download {name}: {error}") from error
            if hashlib.sha256(partial.read_bytes()).hexdigest() != digest:
                partial.unlink()
                raise Unsupported(f"SHA-256 mismatch for {name}")
            partial.replace(archive)
        with tarfile.open(archive) as files:
            files.extractall(directory, filter="data")
    return directory


def weights(teacher, files=None):
    hub = Path(os.environ.get("HF_HOME", Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "huggingface")) / "hub"
    cache = Path(os.environ.get("HF_HUB_CACHE", os.environ.get("HUGGINGFACE_HUB_CACHE", hub)))
    files = files or teacher["files"]
    snapshot = cache / ("models--" + teacher["repo"].replace("/", "--")) / "snapshots" / teacher["revision"]
    if any(not (snapshot / file).is_file() for file in files):
        try:
            from huggingface_hub import snapshot_download
            snapshot_download(teacher["repo"], revision=teacher["revision"], allow_patterns=files)
        except Exception as error:
            raise Unsupported(f"Weights are not available: {type(error).__name__}: {error}") from error
    return snapshot / files[0]


# ---------------------------------------------------------------- flags from the help text

def option_block(text, flag):
    lines = text.splitlines()
    for number, line in enumerate(lines):
        if re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", line) and re.match(r"\s{0,8}-", line):
            block = [line]
            for more in lines[number + 1:]:
                if re.match(r"\s{0,8}-", more):
                    break
                block.append(more)
            return "\n".join(block)
    return None


def has_flag(text, flag):
    return option_block(text, flag) is not None


def find_flags(text):
    """Names for speculative decoding and cheap flags, as this build's --help spells them."""
    found = {}
    spec = option_block(text, "--spec-type")
    values = re.findall(r"[a-z][\w-]*", spec) if spec else []
    mtp = next((value for value in values if "mtp" in value), None)
    dspark = next((value for value in values if "dspark" in value), None)
    found["mtp"] = ["--spec-type", mtp] if mtp else None
    if not mtp:
        # Some builds spell it as its own switch.
        switch = re.search(r"(?<![\w-])(--[\w-]*mtp[\w-]*)", text)
        found["mtp"] = [switch.group(1)] if switch else None
    found["dspark"] = ["--spec-type", dspark] if dspark else None
    found["draft_max"] = next((flag for flag in ("--spec-draft-n-max", "--draft-max", "--draft-n-max", "--spec-draft-max")
                               if has_flag(text, flag)), None)
    found["draft_model"] = next((flag for flag in ("-md", "--model-draft", "--spec-draft-model", "--draft-model")
                                 if has_flag(text, flag)), None)
    dedicated = re.search(r"(?<![\w-])(--[\w-]*dspark[\w-]*model[\w-]*)", text)
    found["dspark_model"] = dedicated.group(1) if dedicated else None
    # Every spelling with mtp or dspark in it, so the result shows what this build offers.
    found["mentions"] = sorted(set(re.findall(r"--[\w-]*(?:mtp|dspark)[\w-]*", text)))
    found["draft_layers"] = next((flag for flag in ("-ngld", "--gpu-layers-draft", "--n-gpu-layers-draft")
                                  if has_flag(text, flag)), None)
    flash = option_block(text, "-fa")
    found["flash"] = None if flash is None else (["-fa", "on"] if re.search(r"on\|off", flash) else ["-fa"])
    found["batch"] = ["-b", "2048", "-ub", "2048"] if has_flag(text, "-ub") and has_flag(text, "-b") else None
    found["cache_reuse"] = ["--cache-reuse", "256"] if has_flag(text, "--cache-reuse") else None
    return found


def server_help(binary, env):
    result = subprocess.run([str(binary), "--help"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=60)
    return result.stdout


# ---------------------------------------------------------------- servers

class Fleet:
    def __init__(self, key, servers, load_seconds, mps, stack=None):
        self.key, self.servers, self.load_seconds, self.mps = key, servers, load_seconds, mps
        self.stack = stack

    def close(self, out):
        if self.stack is not None:
            self.stack.close()
        else:
            for server in self.servers.values():
                stop(server["process"])
        write_pids(out)
        if self.mps:
            subprocess.run(["nvidia-cuda-mps-control"], input="quit\n", text=True, timeout=30, check=False)


def log_tail(path, start, lines=12):
    with Path(path).open("rb") as stream:
        stream.seek(start)
        text = stream.read().decode(errors="replace")
    return "\n".join(text.strip().splitlines()[-lines:])


def start_fleet(config, ctx, deadline):
    """Start the config's servers one after the other, as production does."""
    spec = config["fleet"]
    key = json.dumps([config["backend"], spec, config.get("mps", False)], sort_keys=True)
    if ctx.fleet is not None and ctx.fleet.key == key:
        return ctx.fleet
    ctx.close_fleet()
    if config["backend"] == "vllm":
        fleet = Fleet(key, {}, {}, False, ExitStack())
        try:
            for name in spec:
                teacher = VLLM_TEACHERS[name]
                port = ctx.port(name)
                alias = f"{name}-{teacher['revision']}"
                began = time.monotonic()
                weights_path = fleet.stack.enter_context(cached_vllm_weights(ctx.binary, ctx.env, name, teacher))
                log_path = ctx.out / f"{name}.server.log"
                start = log_path.stat().st_size if log_path.exists() else 0
                process = fleet.stack.enter_context(serve_vllm(
                    ctx.binary / "vllm", weights_path, name, alias, port, teacher, ctx.env, ctx.out,
                    deadline=deadline))
                STARTED.append((process, name))
                write_pids(ctx.out)
                fleet.servers[name] = {"process": process, "port": port, "alias": alias,
                                       "command": [str(arg) for arg in process.args[1:]],
                                       "slots": teacher["max_num_seqs"], "log": log_path, "start": start,
                                       "vllm": True}
                fleet.load_seconds[name] = {"seconds": round(time.monotonic() - began, 2), "warm": False}
        except BaseException:
            fleet.close(ctx.out)
            raise
        ctx.fleet = fleet
        return fleet
    if config["backend"] == "new":
        binary, env = locate_backend(ctx.new_backend(deadline))
    else:
        binary, env = ctx.binary, ctx.env
    mps = False
    if config.get("mps"):
        if shutil.which("nvidia-cuda-mps-control") is None:
            raise Unsupported("nvidia-cuda-mps-control is not installed")
        if gpu_query("compute-apps=pid"):
            raise Unsupported("The GPU already has compute processes, so MPS is not started")
        subprocess.run(["nvidia-cuda-mps-control", "-d"], check=True, timeout=30)
        mps = True
    servers, load_seconds = {}, {}
    fleet = Fleet(key, servers, load_seconds, mps)
    try:
        for name, setting in spec.items():
            teacher = ctx.teachers[name]
            slots = setting["slots"]
            model = weights(teacher)
            command = [str(binary), "-m", str(model), "--alias", f"{name}-{teacher['revision']}", "--jinja",
                       "--reasoning", "off", "-ngl", "all", "--device", "CUDA0", "--host", "127.0.0.1",
                       "--port", str(ctx.port(name)), "-np", str(slots), "-c", str(slots * CONTEXT_PER_SLOT)]
            draft = weights(teacher, [DSPARK_FILE]) if "{draft}" in setting.get("args", ()) else None
            command += [str(draft) if item == "{draft}" else item for item in setting.get("args", ())]
            log_path = ctx.out / f"{config['backend']}-{name}.server.log"
            log_path.touch()
            start = log_path.stat().st_size
            began = time.monotonic()
            with log_path.open("ab") as stream:
                process = subprocess.Popen(command, env=env, stdout=stream, stderr=subprocess.STDOUT,
                                           stdin=subprocess.DEVNULL, start_new_session=True)
            STARTED.append((process, name))
            write_pids(ctx.out)
            servers[name] = {"process": process, "port": ctx.port(name), "alias": f"{name}-{teacher['revision']}", "command": command[1:],
                             "slots": slots, "log": log_path, "start": start}
            while True:
                if process.poll() is not None:
                    raise Unsupported(f"{name} exited with {process.returncode}: {log_tail(log_path, start)}")
                if time.monotonic() > deadline:
                    raise Unsupported(f"{name} was not healthy before the time limit: {log_tail(log_path, start)}")
                try:
                    with urlopen(f"http://127.0.0.1:{ctx.port(name)}/health", timeout=2) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.5)
            load_seconds[name] = {"seconds": round(time.monotonic() - began, 2),
                                  "warm": name in ctx.loaded}
            ctx.loaded.add(name)
            log(f"{name} up in {load_seconds[name]['seconds']} s ({slots} slots)")
    except BaseException:
        fleet.close(ctx.out)
        raise
    ctx.fleet = fleet
    return fleet


# ---------------------------------------------------------------- requests

def parse_reply(text):
    lines = text.strip().splitlines()
    if len(lines) >= 3 and lines[0].lower() in {"```", "```json"} and lines[-1] == "```":
        text = "\n".join(lines[1:-1])
    return json.loads(text)


def validator_for(schema):
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        return None
    return Draft202012Validator(schema)


def send_one(server, item, model, stage, effort, deadline):
    options = json.loads(json.dumps(item["options"][model]))
    if effort is not None and "chat_template_kwargs" in options:
        options["chat_template_kwargs"] = {**options["chat_template_kwargs"], "reasoning_effort": effort}
    payload = {"model": server["alias"], "messages": item["messages"], **options}
    result = {"id": item["id"], "tokens": 0, "seconds": 0.0, "invalid": None, "unfinished": False}
    if time.monotonic() >= deadline:
        result["unfinished"] = True
        return result
    began = time.monotonic()
    timings = {}

    def send(body):
        request = Request(f"http://127.0.0.1:{server['port']}/v1/chat/completions",
                          data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=max(1.0, deadline - time.monotonic())) as response:
            raw = json.load(response)
        timings.update(raw.get("timings") or {})
        return TeacherReply.from_response(raw)

    try:
        reply = vllm_complete(model, payload, send) if server.get("vllm") else send(payload)
    except HTTPError as error:
        result.update(invalid=f"HTTP {error.code}", seconds=time.monotonic() - began)
        return result
    except (OSError, ValueError) as error:
        result.update(unfinished=True, seconds=time.monotonic() - began, error=f"{type(error).__name__}: {error}")
        return result
    result["seconds"] = time.monotonic() - began
    result["tokens"] = reply.completion_tokens
    result["draft"] = [timings.get("draft_n") or 0, timings.get("draft_n_accepted") or 0]
    if reply.finish_reason == "length":
        result["invalid"] = "cut off"
        return result
    try:
        answer = parse_reply(reply.content)
        if not isinstance(answer, dict):
            raise ValueError("not an object")
    except ValueError:
        result["invalid"] = "not JSON"
        return result
    checker = validator_for(options["response_format"]["schema"])
    if checker is not None and not checker.is_valid(answer):
        result["invalid"] = "schema"
        return result
    if stage == "annotate":
        result.update(verdict=answer.get("verdict"), rules=sorted(answer.get("violated_policies") or []))
    else:
        checks = answer.get("label_checks") or {}
        if isinstance(checks, list):
            checks = {entry["variant"]: entry for entry in checks}
        result["checks"] = {variant: entry["label_correct"] for variant, entry in checks.items()}
    return result


def run_jobs(config, fleet, requests, deadline):
    began = time.monotonic()
    pools, futures = [], {}
    gates = {name: BoundedSemaphore(server["slots"]) for name, server in fleet.servers.items()}

    def send(model, stage, item):
        with gates[model]:
            return send_one(fleet.servers[model], item, model, stage, config.get("effort"), deadline)

    for model, stage in config["jobs"]:
        server = fleet.servers[model]
        items = requests[stage]
        if not items:
            continue
        # Fill every slot, so a large batch is really tested. Copies are not scored.
        copies = [dict(item, id=f"{item['id']}#{n}") if n else item
                  for n in range(ceil(server["slots"] / len(items)))
                  for item in items][:max(len(items), server["slots"])]
        pool = ThreadPoolExecutor(server["slots"])
        pools.append(pool)
        futures[model, stage] = [pool.submit(send, model, stage, item)
                                 for item in copies]
    done = {key: [future.result() for future in group] for key, group in futures.items()}
    for pool in pools:
        pool.shutdown()
    wall = max(time.monotonic() - began, 1e-9)
    jobs = {}
    for (model, stage), replies in done.items():
        finished = [reply for reply in replies if not reply["unfinished"]]
        jobs[f"{model}/{stage}"] = {
            "requests": len(replies), "finished": len(finished), "unfinished": len(replies) - len(finished),
            "invalid": sum(reply["invalid"] is not None for reply in finished),
            "tokens": sum(reply["tokens"] for reply in finished),
            "errors": sorted({reply["error"] for reply in replies if "error" in reply})[:3],
            "median_latency": round(statistics.median(reply["seconds"] for reply in finished), 2) if finished else None,
            "draft": [sum(reply.get("draft", (0, 0))[i] for reply in finished) for i in (0, 1)],
            "replies": {reply["id"]: {key: value for key, value in reply.items() if key in {"verdict", "rules", "checks", "invalid"}}
                        for reply in finished if "#" not in reply["id"]},
        }
    return wall, jobs


def draft_from_log(fleet):
    """Acceptance printed by the server, for builds that leave it out of the reply."""
    accepted = generated = 0
    for server in fleet.servers.values():
        for match in re.finditer(r"draft acceptance rate\s*=\s*[\d.]+\s*\(\s*(\d+) accepted /\s*(\d+) generated",
                                 log_tail(server["log"], server["start"], 100000)):
            accepted += int(match.group(1))
            generated += int(match.group(2))
    return [generated, accepted]


def run_config(config, ctx, deadline):
    peak = Peak()
    peak.start()
    began = time.monotonic()
    try:
        fleet = start_fleet(config, ctx, deadline)
        loaded = time.monotonic() - began
        wall, jobs = run_jobs(config, fleet, ctx.requests, deadline)
    finally:
        top = peak.finish()
    draft = [sum(job["draft"][i] for job in jobs.values()) for i in (0, 1)]
    if not draft[0]:
        draft = draft_from_log(fleet)
    tokens = sum(job["tokens"] for job in jobs.values())
    finished = sum(job["finished"] for job in jobs.values())
    return {
        "status": "ok", "title": config["title"], "wall_seconds": round(wall, 2), "tokens": tokens,
        "tok_s": round(tokens / wall, 2), "finished": finished,
        "requests": sum(job["requests"] for job in jobs.values()),
        "seconds_per_request": round(wall / finished, 2) if finished else None,
        "tokens_per_request": round(tokens / finished, 1) if finished else None,
        "invalid": sum(job["invalid"] for job in jobs.values()),
        "partial": any(job["unfinished"] for job in jobs.values()),
        "peak_mib": top, "draft_acceptance": round(draft[1] / draft[0], 3) if draft[0] else None,
        "models": list(config["fleet"]), "load": fleet.load_seconds, "setup_seconds": round(loaded, 1), "jobs": jobs,
        "commands": {name: server["command"] for name, server in fleet.servers.items()},
    }


# ---------------------------------------------------------------- the configurations

def fleet_of(models, slots, args=()):
    return {name: {"slots": slots, "args": list(args)} for name in models}


def configurations(flags, backend="llama"):
    if backend == "vllm":
        return [
            dict(id=f"vllm-group-{index}", title=f"vLLM: {' + '.join(group)}", backend="vllm",
                 fleet={name: {"slots": VLLM_TEACHERS[name]["max_num_seqs"]} for name in group},
                 jobs=tuple((name, stage) for name, stage in VLLM_JOBS if name in group), limit=600)
            for index, group in enumerate(INFERENCE["vllm"]["residency_groups"], 1)
        ]

    def solo(model, slots, args=(), **more):
        return dict(fleet=fleet_of([model], slots, args), backend="old", jobs=[(model, STAGES[model])],
                    limit=300, **more)

    def speculative(kind, model, slots, n):
        draft = flags.get("draft_max")
        use = flags.get(kind)
        if not use or not draft:
            reason = f"this build's --help has no {kind} option" if not use else "this build's --help has no draft length option"
            return dict(solo(model, slots), unsupported=reason)
        args = [*use, draft, str(n)]
        if kind == "dspark":
            draft_model = flags.get("dspark_model") or flags.get("draft_model")
            if not draft_model:
                return dict(solo(model, slots), unsupported="this build's --help has no draft model option")
            args += [draft_model, "{draft}"] + ([flags["draft_layers"], "all"] if flags.get("draft_layers") else [])
        return solo(model, slots, args)

    resident = dict(fleet=fleet_of(["serenity", "qwen4", "inkling", "muse"], 4), backend="old", limit=600,
                    jobs=[("qwen4", "annotate"), ("muse", "annotate"), ("inkling", "review")])
    review = dict(resident, jobs=[("inkling", "review")], limit=300)
    items = [
        ("baseline", "As production: four models resident, 4 slots each", resident),
        ("review-effort-none", "Inkling review, reasoning_effort none", dict(review, effort="none")),
        ("review-effort-minimal", "Inkling review, reasoning_effort minimal", dict(review, effort="minimal")),
        ("review-effort-low", "Inkling review, low, alone (control)", dict(review, effort="low")),
    ]
    for model in ("inkling", "qwen4", "muse"):
        for slots in (16, 32):
            items.append((f"solo-{model}-{slots}", f"{model} alone, {slots} slots", solo(model, slots)))
    items.append(("solo-qwen4-4", "qwen4 alone, 4 slots", solo("qwen4", 4)))
    for slots in (16, 4):
        for n in (2, 3, 1):
            items.append((f"mtp-qwen4-{slots}-n{n}", f"qwen4 MTP head, {slots} slots, draft {n}",
                          speculative("mtp", "qwen4", slots, n)))
    items.append(("solo-inkling-4", "inkling alone, 4 slots", solo("inkling", 4)))
    for slots in (16, 4):
        items.append((f"dspark-inkling-{slots}-n3", f"inkling with DSpark draft, {slots} slots, draft 3",
                      speculative("dspark", "inkling", slots, 3)))
    items += [(f"newest-{model}", f"Best {model} setup on {NEW_BUILD['release']} (llama.cpp v1.2.0)", dict(derive="newest", model=model))
              for model in ("inkling", "qwen4", "muse")]
    for name, flag, title in (("flash", "flash", "-fa on"), ("batch", "batch", "-b/-ub 2048"),
                              ("cache-reuse", "cache_reuse", "prompt cache reuse")):
        items.append((f"cheap-{name}", f"Best inkling setup with {title}", dict(derive="cheap", flag=flag)))
    items.append(("cheap-mps", "Baseline fleet under CUDA MPS", dict(resident, mps=True)))
    items.append(("solo-muse-4", "muse alone, 4 slots", solo("muse", 4)))
    return [dict(config, id=name, title=title) for name, title, config in items]


def agreement(base, job):
    """Counts of requests where a job's replies equal the baseline's replies."""
    counts = {"verdict": [0, 0], "rules": [0, 0], "label_correct": [0, 0]}
    for name, ours in job["replies"].items():
        theirs = base["replies"].get(name)
        if theirs is None or theirs["invalid"] is not None:
            continue
        for field, key in (("verdict", "verdict"), ("rules", "rules"), ("label_correct", "checks")):
            if key in theirs:
                counts[field][1] += 1
                counts[field][0] += ours["invalid"] is None and ours.get(key) == theirs[key]
    return {field: pair for field, pair in counts.items() if pair[1]}


def agreement_text(results, entry):
    base = results.get("baseline")
    if base is None or base["status"] != "ok":
        return "-"
    if entry is base:
        return "reference"
    parts = []
    for name, job in entry["jobs"].items():
        if name in base["jobs"]:
            for field, (same, total) in agreement(base["jobs"][name], job).items():
                parts.append(f"{name.split('/')[0]} {LETTERS[field]} {same}/{total}")
    return ", ".join(parts) or "-"


def agreement_ratio(results, entry):
    base = results.get("baseline")
    if base is None or base["status"] != "ok":
        return 1.0
    pairs = [pair for name, job in entry["jobs"].items() if name in base["jobs"]
             for pair in agreement(base["jobs"][name], job).values()]
    return min((same / total for same, total in pairs), default=1.0)


def best_for(results, model):
    """Fastest finished solo setup of a model that still agrees with the baseline."""
    rows = [(entry["tok_s"], name) for name, entry in results.items()
            if entry["status"] == "ok" and not entry["partial"] and entry["models"] == [model] and entry["jobs"].keys() == {f"{model}/{STAGES[model]}"}
            and not name.startswith(("newest", "cheap")) and agreement_ratio(results, entry) >= 0.9]
    return max(rows)[1] if rows else None


def derive(config, results, configs):
    by_id = {item["id"]: item for item in configs}
    if config["derive"] == "newest":
        best = best_for(results, config["model"])
        if best is None:
            return dict(config, unsupported=f"no finished {config['model']} setup to repeat")
        return dict(by_id[best], id=config["id"], title=config["title"], backend="new", limit=420)
    best = best_for(results, "inkling")
    if best is None:
        return dict(config, unsupported="no finished inkling setup to extend")
    base = by_id[best]
    flags = config["flags"][config["flag"]]
    if flags is None:
        return dict(config, unsupported="this build's --help has no such option")
    fleet = {name: {**setting, "args": [*setting.get("args", ()), *flags]} for name, setting in base["fleet"].items()}
    return dict(base, id=config["id"], title=config["title"], fleet=fleet)


# ---------------------------------------------------------------- results and table

def save(out, results, meta):
    text = json.dumps({"meta": meta, "configs": results}, indent=1)
    (out / "results.json.tmp").write_text(text)
    (out / "results.json.tmp").replace(out / "results.json")
    (out / "table.txt").write_text(format_table(results) + "\n")


def format_table(results):
    # Agreement: v verdict, r cited rules, c label_correct, as same/compared requests.
    rows = [("configuration", "out tok/s", "s/request", "tok/request", "agreement with baseline",
             "invalid", "peak GiB", "draft acc")]
    notes = []
    for name, entry in results.items():
        if entry["status"] != "ok":
            notes.append(f"{name}: {entry['status']}: {entry.get('reason', '')}")
            continue
        peak = entry["peak_mib"]
        rows.append((name + ("*" if entry["partial"] else ""), f"{entry['tok_s']:.1f}",
                     "-" if entry["seconds_per_request"] is None else f"{entry['seconds_per_request']:.2f}",
                     "-" if entry["tokens_per_request"] is None else f"{entry['tokens_per_request']:.0f}",
                     agreement_text(results, entry), str(entry["invalid"]),
                     "-" if peak is None else f"{peak / 1024:.1f}",
                     "-" if entry["draft_acceptance"] is None else f"{entry['draft_acceptance']:.2f}"))
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines = ["  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in rows]
    if any(entry["status"] == "ok" and entry["partial"] for entry in results.values()):
        lines.append("* time limit reached before every request finished")
    loads = [f"{name}/{model} {load['seconds']}s{' warm' if load['warm'] else ''}"
             for name, entry in results.items() if entry["status"] == "ok" for model, load in entry["load"].items()]
    if loads:
        lines.append("load seconds: " + ", ".join(loads))
    return "\n".join(lines + notes)


class Context:
    def __init__(self, args):
        self.out = Path(args.out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.requests = json.loads(Path(args.requests).read_text())
        self.teachers = json.loads((ROOT / "configs/teachers.json").read_text())
        if args.backend == "vllm":
            require_vllm_disk(vllm_model_cache(VLLM_VENV / "bin"), VLLM_TEACHERS)
            self.binary, self.env = install_vllm(self.out, existing=True)
        else:
            self.binary, self.env = locate_backend(BACKEND)
        self.fleet = None
        self.loaded = set()
        self.ports = {}
        self.new = None

    def port(self, name):
        return self.ports.setdefault(name, PORT + len(self.ports))

    def new_backend(self, deadline):
        if self.new is None:
            self.new = install_new_build(deadline)
        return self.new

    def close_fleet(self):
        if self.fleet is not None:
            self.fleet.close(self.out)
            self.fleet = None


def run(args):
    problems = preflight()
    if problems:
        print("Refusing to run:", "; ".join(problems), flush=True)
        return 3
    ctx = Context(args)
    meta = {"flags": None, "differences": ctx.requests.get("meta", {}).get("differences", []),
            "requests": {stage: len(ctx.requests[stage]) for stage in ("annotate", "review")}}
    path = ctx.out / "results.json"
    results = json.loads(path.read_text())["configs"] if path.exists() else {}
    atexit.register(stop_all)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: sys.exit(143))
    flags = find_flags(server_help(ctx.binary, ctx.env)) if args.backend == "llama" else {}
    meta["flags"] = flags
    log("flags from --help:", json.dumps(flags))
    started = time.monotonic()
    configs = configurations(flags, args.backend)
    wanted = set(args.only.split(",")) if args.only else None
    try:
        for config in configs:
            name = config["id"]
            if (wanted and name not in wanted) or (name in results and not args.retry):
                continue
            if "derive" in config:
                config = derive(dict(config, flags=flags), results, configs)
            remaining = args.budget_seconds - (time.monotonic() - started)
            if remaining < 45:
                log(f"{args.budget_seconds} s budget used, stopping before {name}")
                break
            log(f"== {name}: {config['title']}")
            if "unsupported" in config:
                results[name] = {"status": "unsupported", "reason": config["unsupported"]}
            else:
                try:
                    results[name] = run_config(config, ctx, time.monotonic() + min(config["limit"], args.max_config_seconds or remaining, remaining))
                except Unsupported as error:
                    results[name] = {"status": "unsupported", "reason": str(error)}
                except Exception as error:
                    results[name] = {"status": "failed", "reason": f"{type(error).__name__}: {error}"}
            log(f"{name}: {results[name]['status']}", results[name].get("reason", ""))
            save(ctx.out, results, meta)
    finally:
        ctx.close_fleet()
        stop_all()
        write_pids(ctx.out)
        save(ctx.out, results, meta)
    print(format_table(results), flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    build.add_argument("--families", required=True)
    build.add_argument("--plan")
    build.add_argument("--out", required=True)
    build.add_argument("--annotate", type=int, default=24)
    build.add_argument("--review", type=int, default=12)
    build.add_argument("--seed", type=int, default=314)
    build.add_argument("--family-seed", default="1:1")
    execute = commands.add_parser("run")
    execute.add_argument("--requests", required=True)
    execute.add_argument("--backend", choices=("llama", "vllm"), default="llama")
    execute.add_argument("--out", required=True)
    execute.add_argument("--budget-seconds", type=int, default=TOTAL_SECONDS)
    execute.add_argument("--only")
    execute.add_argument("--max-config-seconds", type=int, help="lower every configuration's own time limit")
    execute.add_argument("--retry", action="store_true", help="run configurations that failed or were unsupported again")
    commands.add_parser("preflight")
    table = commands.add_parser("table")
    table.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "build":
        sys.path.insert(0, str(ROOT))
        plan = args.plan or next((p for p in [Path(args.families).with_name("pilot_plan.jsonl")] if p.is_file()), None)
        built = build_requests(args.families, plan, args.annotate, args.review, args.seed, args.family_seed)
        Path(args.out).write_text(json.dumps(built))
        print(f"{len(built['annotate'])} annotate and {len(built['review'])} review requests from {built['meta']['families']} families")
        return 0
    if args.command == "preflight":
        problems = preflight()
        print("; ".join(problems) or "ok")
        return 3 if problems else 0
    if args.command == "table":
        print(format_table(json.loads((Path(args.out) / "results.json").read_text())["configs"]))
        return 0
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
