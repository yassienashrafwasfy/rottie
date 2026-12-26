"""Install and serve the pinned G4 teacher backends."""

import atexit
import json
import os
import re
import shutil
import signal
import subprocess
import sys
from contextlib import contextmanager, suppress
from dataclasses import replace
from fcntl import LOCK_EX, LOCK_SH, LOCK_UN, flock
from http.client import HTTPException
from pathlib import Path
from socket import create_connection
from threading import BoundedSemaphore, Lock
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from inference import LLAMA_THINKING_ALLOWANCE, draft_args
from offline import MIN_REASONING_WORDS, schema_branches


ROOT = Path(__file__).resolve().parent
TEACHERS = json.loads((ROOT / "configs/teachers.json").read_text())
VLLM_TEACHERS = json.loads((ROOT / "configs/vllm_teachers.json").read_text())
CONTEXT_PER_SLOT = 16384
REQUEST_TIMEOUT = 90


def public_env():
    env = {key: value for key, value in os.environ.items()
           if key not in {"HF_TOKEN", "HF_PUSH_TOKEN", "HUGGING_FACE_HUB_TOKEN"}}
    return {**env, "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1"}


VLLM_VERSION = "0.36.0rc1.dev458+g4d3f03659"
VLLM_WHEEL_INDEX = "https://wheels.vllm.ai/4d3f03659c0646f923e3dd68edf72817cd533298"
VLLM_THINKING_ALLOWANCE = 16384
VLLM_CONTEXT = CONTEXT_PER_SLOT + VLLM_THINKING_ALLOWANCE
MUSE_HANDOFF_VERSION = "vllm-muse-two-pass-v4"
VLLM_DISK_RESERVE = 20 * 10**9
VLLM_VENV = Path("/content/vllm-venv")


def install_vllm(work, *, existing=False):
    env = public_env()
    for key in ("UV_SYSTEM_PYTHON", "PYTHONPATH", "UV_PRERELEASE", "UV_CONSTRAINT", "UV_BUILD_CONSTRAINT"):
        env.pop(key, None)
    python = VLLM_VENV / "bin/python"
    missing = f"Need the existing vLLM {VLLM_VERSION} environment at {VLLM_VENV}"
    executable = None

    def uv(*args):
        nonlocal executable
        if executable is None:
            executable = ["uv"] if shutil.which("uv", path=env.get("PATH", os.defpath)) else []
        if not executable:
            subprocess.run([sys.executable, "-m", "pip", "install", "uv"], env=env, check=True)
            executable = [sys.executable, "-m", "uv"]
        subprocess.run([*executable, *args], env=env, check=True)

    if not python.is_file():
        if existing:
            raise RuntimeError(missing)
        uv("venv", "--python", "3.12", VLLM_VENV)
    version_command = [python, "-c", "import vllm, torch, huggingface_hub; "
                       "print(vllm.__version__, torch.__version__, huggingface_hub.__version__)"]
    version = subprocess.run(version_command, env=env, capture_output=True, text=True)
    if version.returncode or version.stdout.split()[:1] != [VLLM_VERSION]:
        if existing:
            raise RuntimeError(missing)
        uv("pip", "install", "--python", python, "-U", f"vllm=={VLLM_VERSION}",
           "huggingface_hub", "--torch-backend=auto", "--prerelease=allow",
           "--extra-index-url", VLLM_WHEEL_INDEX)
    versions = subprocess.check_output(version_command, env=env, text=True).split()
    if len(versions) != 3 or versions[0] != VLLM_VERSION:
        raise RuntimeError(f"Unexpected vLLM environment versions: {versions}")
    work.mkdir(parents=True, exist_ok=True)
    (work / "vllm_versions.json").write_text(json.dumps(
        dict(zip(("vllm", "torch", "huggingface_hub"), versions)), indent=2) + "\n")
    bin_dir = VLLM_VENV / "bin"
    env.update(VIRTUAL_ENV=str(VLLM_VENV), PATH=f"{bin_dir}:{env.get('PATH', os.defpath)}")
    kernels = VLLM_VENV / f"kernels-{VLLM_VERSION}"
    if not kernels.exists():
        subprocess.run([bin_dir / "vllm", "download-kernels"], env=env, check=True, timeout=600)
        kernels.touch()
    if not existing:
        subprocess.run([sys.executable, "-m", "pip", "install", "pyarrow", "langid"], env=env, check=True)
    print(f"vLLM {versions[0]} | torch {versions[1]} | huggingface_hub {versions[2]}", flush=True)
    return bin_dir, env


def vllm_model_cache(bin_dir):
    return bin_dir.parent.parent / "vllm-models"


def vllm_weights_ready(weights):
    return (weights / ".download-complete").is_file()


def require_vllm_disk(cache, models):
    missing = [name for name, config in models.items()
               if not vllm_weights_ready(cache / name / config["revision"])]
    required = sum(models[name]["weights_bytes"] for name in missing) + VLLM_DISK_RESERVE
    filesystem = next(path for path in (cache, *cache.parents) if path.is_dir())
    free = shutil.disk_usage(filesystem).free
    detail = f"{free / 10**9:.2f} GB free on {filesystem}, need {required / 10**9:.2f} GB including the 20 GB reserve"
    if free < required:
        raise RuntimeError(f"{', '.join(missing) or 'vLLM cache'}: {detail}")
    return detail


def download_vllm(bin_dir, env, name, config):
    cache = vllm_model_cache(bin_dir)
    cache.mkdir(parents=True, exist_ok=True)
    model = cache / name
    weights = model / config["revision"]
    ready = weights / ".download-complete"
    if vllm_weights_ready(weights):
        return weights

    require_vllm_disk(cache, {name: config})
    includes = [
        option for pattern in ("*.safetensors", "*.json", "*.jinja", "*.model", "*.txt", "*.tiktoken")
        for option in ("--include", pattern)
    ]
    subprocess.run([bin_dir / "hf", "download", config["repo"], "--revision", config["revision"],
                    "--local-dir", weights, *includes, "--exclude", "*.py", "--exclude", "*.pt",
                    "--exclude", "*.bin", "--exclude", "*.pkl"],
                   env={**env, "HF_XET_CHUNK_CACHE_SIZE_BYTES": "0"}, check=True, timeout=3600)
    free = shutil.disk_usage(cache).free
    if free < VLLM_DISK_RESERVE:
        raise RuntimeError(f"{name} download exceeded its disk estimate and breached the 20 GB reserve")
    ready.touch()
    return weights


@contextmanager
def cached_vllm_weights(bin_dir, env, name, config):
    cache = vllm_model_cache(bin_dir)
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / ".lock").open("a") as lock, (cache / f".{name}.lease").open("a") as lease:
        flock(lock, LOCK_EX)
        if not vllm_weights_ready(cache / name / config["revision"]):
            flock(lease, LOCK_EX)
        weights = download_vllm(bin_dir, env, name, config)
        flock(lease, LOCK_SH)
        flock(lock, LOCK_UN)
        yield weights


def vllm_schema(schema, *, backend="guidance"):
    """Compile the teacher schema into the JSON-schema subset used by vLLM."""
    if isinstance(schema, bool):
        return schema

    result = dict(schema)
    # Neither backend tracks previously generated array values. Full JSON
    # Schema validation still checks uniqueness, including arrays of objects.
    result.pop("uniqueItems", None)
    # The category pattern already requires a nonempty string. XGrammar
    # rejects a schema that combines pattern with an explicit length bound.
    if result.get("pattern") == r"^S(0[1-9]|1[0-9]|20)$" and result.get("minLength") == 1:
        del result["minLength"]
    if "pattern" in result and "maxLength" in result and backend == "xgrammar":
        # XGrammar cannot combine a regex with an explicit length bound.
        del result["maxLength"]
    for key in ("properties", "$defs"):
        if key in result:
            result[key] = {name: vllm_schema(child, backend=backend) for name, child in result[key].items()}
            reasoning = result[key].get("reasoning", {})
            if backend == "guidance" and isinstance(reasoning, dict) and {"pattern", "maxLength"} <= reasoning.keys():
                # Guidance's combined regex exceeds its complexity limit. Keep the
                # length bounds in decoding and enforce the word count in validation.
                del reasoning["pattern"]
                reasoning["minLength"] = 2 * MIN_REASONING_WORDS - 1
    for key in ("anyOf", "prefixItems"):
        if key in result:
            result[key] = [vllm_schema(child, backend=backend) for child in result[key]]
    for key in ("items", "additionalProperties"):
        if key in result:
            result[key] = vllm_schema(result[key], backend=backend)

    # These writer tuples already require exactly as many turns as the prefix.
    if "prefixItems" in result and result.get("maxItems") == len(result["prefixItems"]):
        result["items"] = False
    # Use explicit branches so the object constraints stay on the object
    # branch of nullable review fields.
    if isinstance(result.get("type"), list):
        types = result.pop("type")
        return {"anyOf": [
            {**result, "type": kind} if kind != "null" else {
                key: value for key, value in {**result, "type": kind}.items()
                if key not in ("properties", "required", "additionalProperties")
            }
            for kind in types
        ]}
    return result


def vllm_payload(payload, *, backend="guidance"):
    result = dict(payload)
    if "response_format" in result:
        result["response_format"] = {"type": "json_schema", "json_schema": {
            "name": "reply", "schema": vllm_schema(result["response_format"]["schema"], backend=backend),
        }}
        if backend == "guidance":
            # Muse writes '"key": "value"'. Forcing '"key":"value"' knocks it off its
            # distribution: replies open with a stray colon or copy the instructions.
            schema = result["response_format"]["json_schema"]["schema"]
            if isinstance(schema, dict):
                schema["x-guidance"] = {"whitespace_flexible": False, "key_separator": ": ", "item_separator": ", "}
    return result


def vllm_complete(name, payload, send, *, config=None):
    config = VLLM_TEACHERS[name] if config is None else config
    answer = vllm_payload(payload, backend=config.get("structured_outputs_backend", "guidance"))
    answer["chat_template_kwargs"] = dict(config["chat_template_kwargs"])
    if name != "muse" or "response_format" not in answer:
        answer["max_tokens"] += VLLM_THINKING_ALLOWANCE - LLAMA_THINKING_ALLOWANCE
        if name != "inkling" or payload.get("temperature") != 0 or "response_format" not in answer:
            return send(answer)
        # Greedy reviews that think past half the allowance never finish, and a
        # greedy retry repeats them. Ask again with less thinking.
        spent = 0
        for effort, saved in ((None, VLLM_THINKING_ALLOWANCE // 2), ("low", VLLM_THINKING_ALLOWANCE // 2), ("none", 0)):
            attempt = {**answer, "max_tokens": answer["max_tokens"] - saved}
            if effort is not None:
                attempt["chat_template_kwargs"] = {**answer["chat_template_kwargs"], "reasoning_effort": effort}
            reply = send(attempt)
            spent += reply.completion_tokens
            if reply.finish_reason != "length":
                break
        return replace(reply, completion_tokens=spent)

    # The pinned Muse parsers hand off at tool calls, not the user channel.
    # Stop the unconstrained pass at the final-answer header and carry only
    # the self-channel text into the grammar-constrained request.
    thinking = {key: value for key, value in answer.items() if key != "response_format"}
    thinking.update(max_tokens=VLLM_THINKING_ALLOWANCE, skip_special_tokens=False,
                    spaces_between_special_tokens=False, stop=["to=user<|message|>"])
    first = send(thinking)
    notes = (first.reasoning or "").strip() or "\n".join(filter(None, (
        part.strip() for part in re.findall(
            r"to=self<\|message\|>(.*?)(?=<\|eo[mt]\|>|<\|start\|>|$)", first.content, re.S
        )
    )))
    first = replace(first, reasoning=notes or None)
    if first.finish_reason == "length":
        return first

    # Reserve the requested final answer before adding notes. Muse's template
    # can also render the JSON schema, and re-encoding the notes may cost more
    # than the original tokens. Byte lengths leave room for both.
    schema = answer["response_format"]["json_schema"]["schema"]
    notes_budget = VLLM_CONTEXT - first.prompt_tokens - answer["max_tokens"] - len(json.dumps(schema, separators=(",", ":"))) - 256
    if notes_budget < 0:
        return replace(first, finish_reason="length")
    forwarded = notes.encode("utf-8")
    if len(forwarded) > notes_budget:
        omission = b"\n[Middle of reasoning omitted]\n"
        if notes_budget <= len(omission):
            forwarded = b""
        else:
            keep = (notes_budget - len(omission)) // 2
            tail = notes_budget - len(omission) - keep
            forwarded = forwarded[:keep] + omission + forwarded[-tail:]

    messages = list(answer["messages"])
    instruction = "Reasoning strength: 0. Emit the final JSON for the original request immediately."
    original = payload["response_format"]["schema"]
    branches = schema_branches(original) if isinstance(original, dict) else ()
    annotation = any("verdict" in branch.get("properties", {}) for branch in branches)
    if any("reasoning" in branch.get("properties", {}) for branch in branches):
        instruction += (" Begin the reasoning value with the target author's name and a fact from the chat. "
                        "Write a prose paragraph in your own words. Leave JSON syntax, field lists and "
                        "instructions outside that value, including any copied from the notes.")
    if forwarded:
        instruction += " Use the supplied prior reasoning as notes for that request."
    if messages and messages[0]["role"] in {"system", "developer"}:
        messages[0] = {**messages[0], "content": instruction + "\n\n" + messages[0]["content"]}
    else:
        messages.insert(0, {"role": "system", "content": instruction})
    if forwarded:
        messages.append({"role": "user", "content": "Prior reasoning for the preceding request:\n"
                         + forwarded.decode("utf-8", errors="ignore")})
    try:
        final = send({**answer, "messages": messages,
                      "chat_template_kwargs": {"enable_thinking": False}})
    except HTTPError as error:
        if error.code == 400:
            # The final request returned no reply, but the reasoning pass ran.
            error.teacher_reply = replace(first, content="", finish_reason="http_400")
        raise
    if annotation:
        final = deduplicate_muse_label(final, original)
    return replace(final, reasoning=notes or None,
                   prompt_tokens=first.prompt_tokens + final.prompt_tokens,
                   completion_tokens=first.completion_tokens + final.completion_tokens)


def deduplicate_muse_label(reply, schema):
    # Guidance cannot enforce uniqueItems. Keep the first record for each evidence ID.
    from benchmark import merge_evidence_entries, parse_teacher_json

    try:
        label = parse_teacher_json(reply, normalize_evidence=False)
    except (ValueError, TypeError):
        return reply

    def dedupe(value, definition):
        if "$ref" in definition:
            definition = schema["$defs"][definition["$ref"].split("/")[-1]]
        if isinstance(value, dict):
            fields = definition.get("properties", {})
            return {key: dedupe(item, fields.get(key, {})) for key, item in value.items()}
        if isinstance(value, list):
            items = [dedupe(item, definition.get("items", {})) for item in value]
            return ([json.loads(item) for item in dict.fromkeys(json.dumps(item, sort_keys=True) for item in items)]
                    if definition.get("uniqueItems") else items)
        return value

    if not isinstance(label, dict):
        return reply
    branch = schema
    if "anyOf" in schema:
        for candidate in schema_branches(schema):
            fields = candidate["properties"]
            decision = fields["verdict"]
            basis = fields.get("allow_basis", {})
            if (label.get("verdict") in decision.get("enum", [decision.get("const")])
                    and label.get("allow_basis") in basis.get("enum", [basis.get("const")])):
                branch = candidate
                break
    clean = merge_evidence_entries(dedupe(label, branch))
    return replace(reply, content=json.dumps(clean, ensure_ascii=False), raw_content=reply.content) if clean != label else reply


def vllm_healthy(base):
    try:
        with urlopen(base + "/health", timeout=2) as response:
            return response.status == 200
    except (OSError, HTTPException):
        return False


class VllmStartFailed(RuntimeError):
    pass


@contextmanager
def serve_vllm(executable, weights, name, alias, port, config, env, work, *, deadline=float("inf")):
    try:
        with create_connection(("127.0.0.1", port), timeout=1):
            raise VllmStartFailed(f"{name} vLLM port {port} is already in use")
    except ConnectionRefusedError:
        pass
    command = [executable, "serve", weights, "--served-model-name", alias,
               "--host", "127.0.0.1", "--port", str(port),
               "--max-model-len", str(VLLM_CONTEXT), "--max-num-seqs", str(config["max_num_seqs"]),
               "--gpu-memory-utilization", str(config.get("gpu_memory_utilization", 0.92))]
    command.extend(("--enable-prefix-caching", "--disable-flashinfer-autotune"))
    command.extend(config["args"])
    if backend := config.get("structured_outputs_backend"):
        command.extend(("--structured-outputs-config.backend", backend))
    # Inkling 2 wraps JSON in a structural tag, which bypasses this option.
    if name == "muse":
        command.append("--structured-outputs-config.disable_any_whitespace=True")
    log_path = work / f"{name}.server.log"
    pid_path = work / f"vllm-{name}.pid"
    with log_path.open("a") as log:
        process = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            pid_path.write_text(str(process.pid))
            deadline = min(deadline, monotonic() + 1200)
            while process.poll() is None and monotonic() < deadline:
                if vllm_healthy(f"http://127.0.0.1:{port}"):
                    break
                sleep(1)
            else:
                raise VllmStartFailed(f"{name} vLLM failed to start. See {log_path}")
            yield process
        finally:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGTERM)
            with suppress(subprocess.TimeoutExpired):
                process.wait(timeout=15)
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            pid_path.unlink(missing_ok=True)


def install(work, *, names=None):
    backend = work / "llama"
    env = {**public_env(), "ROTTIE_BACKEND_DIR": str(backend), "CUDA_VISIBLE_DEVICES": "0"}
    env.pop("ROTTIE_BACKEND_CHECKSUMS", None)
    subprocess.run(["bash", ROOT / "run_g4_smoke.sh", work, "--backend-only"],
                   env=env, check=True)
    subprocess.run([sys.executable, "-m", "pip", "install",
                    "huggingface_hub==1.27.0", "jsonschema==4.26.0", "pyarrow", "langid"], env=env, check=True)
    from huggingface_hub import snapshot_download

    models = {}
    for name in TEACHERS if names is None else names:
        config = TEACHERS[name]
        snapshot = Path(snapshot_download(
            config["repo"], revision=config["revision"], allow_patterns=config["files"],
            cache_dir=work / "models", token=False,
        ))
        assert all((snapshot / file).is_file() for file in config["files"]), name
        models[name] = snapshot / config["files"][0]

    server = next(backend.rglob("llama-server"))
    cudart = next(backend.rglob("libcudart.so.12"))
    libraries = [str(server.parent), str(cudart.parent), str(backend)]
    if env.get("LD_LIBRARY_PATH"):
        libraries.append(env["LD_LIBRARY_PATH"])
    return server, models, {**env, "LD_LIBRARY_PATH": ":".join(libraries)}


def smi(query):
    return subprocess.check_output(
        ["nvidia-smi", query, "--format=csv,noheader,nounits", "-i", "0"], text=True,
    ).strip()


class Server:
    def __init__(self, name, port, executable, model, env, work):
        self.name = name
        self.alias = f"{name}-{TEACHERS[name]['revision']}"
        self.base = f"http://127.0.0.1:{port}"
        self.command = [str(executable), "-m", str(model), "--alias", self.alias,
                        "--jinja", "--reasoning", "off", "-ngl", "all", "--device", "CUDA0",
                        "--host", "127.0.0.1", "--port", str(port), *draft_args(name)]
        self.env = env
        self.log = work / f"{name}.server.log"
        self.process = None
        self.lock = Lock()
        self.restarts = 0
        atexit.register(self.close)

    def healthy(self):
        if self.process is None or self.process.poll() is not None:
            return False
        try:
            with urlopen(self.base + "/health", timeout=2) as response:
                return response.status == 200 and json.load(response)["status"] == "ok"
        except (OSError, HTTPException, ValueError, KeyError, TypeError):
            return False

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def launch(self, slots):
        self.slots = slots
        with self.log.open("a") as log:
            self.process = subprocess.Popen(
                [*self.command, "-np", str(slots), "-c", str(CONTEXT_PER_SLOT * slots)],
                env=self.env, stdout=log, stderr=subprocess.STDOUT,
            )

    def await_health(self, deadline, stop=None):
        while (self.process.poll() is None and monotonic() < deadline
               and not (stop and stop.is_set())):
            if self.healthy():
                return True
            sleep(1)
        self.close()
        return False

    def live_process(self, stop):
        with self.lock:
            while self.process.poll() is not None and self.restarts < 3 and not stop.is_set():
                self.restarts += 1
                self.launch(self.slots)
                if self.await_health(monotonic() + 300, stop):
                    print(f"Restarted {self.name} ({self.restarts}/3)", flush=True)
            if stop.is_set():
                raise ConnectionError("Generation stopped")
            if self.process.poll() is not None:
                raise ConnectionError(f"{self.name} exhausted its restart budget")
            return self.process

    def complete(self, stop, messages, **options):
        from benchmark import TeacherReply

        payload = {"model": self.alias, "messages": messages, **options}
        request = Request(self.base + "/v1/chat/completions", data=json.dumps(payload).encode(),
                          headers={"Content-Type": "application/json"})
        with self.semaphore:
            while not stop.is_set():
                process = self.live_process(stop)
                try:
                    with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                        result = json.load(response)
                    try:
                        return TeacherReply.from_response(result)
                    except (AttributeError, IndexError) as error:
                        raise ValueError("Malformed teacher response envelope") from error
                except HTTPError:
                    raise
                except (OSError, HTTPException) as error:
                    # Retry only if the request lost its server. Stage retries handle bad replies.
                    if process.poll() is None:
                        try:
                            process.wait(timeout=0.5)
                        except subprocess.TimeoutExpired:
                            raise ConnectionError("Teacher connection ended") from error
        raise ConnectionError("Generation stopped")


def start_servers(work, executable, models, env):
    servers = {name: Server(name, port, executable, model, env, work)
               for port, (name, model) in enumerate(models.items(), 18690)}
    try:
        for slots in (4, 2, 1):
            for server in servers.values():
                server.launch(slots)
            deadline = monotonic() + 300
            if all(server.await_health(deadline) for server in servers.values()):
                break
            for server in servers.values():
                server.close()
        else:
            raise AssertionError(f"Could not start all models at one slot. See {work}/*.server.log")
        for server in servers.values():
            server.semaphore = BoundedSemaphore(slots)
        assert all(server.healthy() for server in servers.values())
        used = {}
        for row in smi("--query-compute-apps=pid,used_gpu_memory").splitlines():
            pid, memory = row.split(",")
            used[int(pid)] = int(memory)
        for server in servers.values():
            memory = used.get(server.process.pid, 0)
            assert memory >= 1024, f"{server.name} is not using its expected GPU memory"
            print(f"{server.name}: {server.slots} slots, {memory:,} MiB GPU")
        print("GPU memory used, total (MiB):", smi("--query-gpu=memory.used,memory.total"))
        return servers
    except BaseException:
        for server in servers.values():
            server.close()
        raise
