import hashlib
import json
import sys
from collections import Counter
from contextlib import contextmanager
from socket import socket
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import g4_servers as servers
from benchmark import ReplyCutOff, TeacherReply, parse_teacher_json, teacher_options
from generate_pilot import VLLM_ROLES, RejectedReview, assignments
from l4 import batch_pilot as batch


FAKE_VLLM = r'''
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Barrier

command = sys.argv[1:]
assert command[0] == "serve" and "--trust-remote-code" not in command
assert "--enable-prefix-caching" in command
def flag(option):
    return command[command.index(option) + 1]
assert flag("--max-model-len") == "32768"
assert float(flag("--gpu-memory-utilization")) == {"inkling": .35, "muse": .55}[
    flag("--served-model-name").split("-", 1)[0]]
alias = flag("--served-model-name")
model = alias.split("-", 1)[0]
assert int(flag("--max-num-seqs")) == 64
assert "--disable-flashinfer-autotune" in command
parser = "inkling" if model == "inkling" else None
if parser:
    assert flag("--reasoning-parser") == parser
else:
    assert "--reasoning-parser" not in command
assert "--structured-outputs-config.enable_in_reasoning=True" not in command
backend = "xgrammar" if model == "inkling" else "guidance"
assert flag("--structured-outputs-config.backend") == backend
assert ("--structured-outputs-config.disable_any_whitespace=True" in command) == (model == "muse")
if alias.startswith("muse"):
    assert flag("--quantization") == "fp8_per_tensor"
elif alias.startswith("inkling"):
    assert "--quantization" not in command and "--dtype" not in command
    assert json.loads(flag("--speculative-config")) == {
        "method": "dspark", "num_speculative_tokens": 7, "draft_sample_method": "probabilistic",
    }
assert flag("--kv-cache-dtype") == "fp8"
print("GPU KV cache size: 262,144 tokens, Maximum concurrency for 32,768 tokens per request: 8.00x", flush=True)
base = Path(os.environ["FAKE_STATE"])
with (base / "launches").open("a") as stream:
    print(alias, file=stream)
barrier = Barrier(int(os.environ.get("FAKE_CONCURRENCY", "1")), timeout=30)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert payload["model"] == alias
        if not (base / "pipeline").exists():
            assert payload["seed"] in {314, 315}
        if model == "muse" and "response_format" not in payload:
            assert payload["chat_template_kwargs"] == {"reasoning_effort": "low"}
            assert payload["max_tokens"] == 16384
            assert payload["stop"] == ["to=user<|message|>"]
            assert not payload["skip_special_tokens"]
            message = {"content": " to=self<|message|>test reasoning<|eom|><|start|>assistant "}
            self.reply(message, "length" if (base / "thinking-cutoff").exists() else "stop")
            return
        assert payload["chat_template_kwargs"] == {
            "inkling": {"reasoning_effort": "medium"}, "muse": {"enable_thinking": False},
        }[model]
        if model == "muse":
            assert payload["messages"][0]["content"].startswith("Reasoning strength: 0.")
            assert payload["messages"][-1]["content"] == "Prior reasoning for the preceding request:\ntest reasoning"
        elif not (base / "pipeline").exists():
            assert payload["max_tokens"] in {32 + 12288, 1024 + 16384}
        schema = payload["response_format"]["json_schema"]
        assert schema["name"] == "reply"
        from fake_g4_server import response_properties
        properties = response_properties(schema["schema"])
        if "items" not in properties and (base / "pipeline").exists():
            from fake_g4_server import answer
            # The fixture checks llama-specific Inkling caps only for the llama alias.
            body = {**payload, "model": "fixture", "response_format": schema}
            result = answer(body)
            if "label_checks" in properties and (base / "review-disagreement").exists():
                result["label_checks"]["anchor"].update(label_correct=False, problem="Recheck the verdict.")
            self.reply({"content": json.dumps(result), "reasoning": "test reasoning"}, "stop")
            return
        assert "uniqueItems" not in properties["items"]
        if "minor_evidence" in properties:
            assert properties["minor_evidence"] == {"anyOf": [
                {"type": "object", "required": ["turn_id"],
                 "properties": {"turn_id": {"const": "t1"}}, "additionalProperties": False},
                {"type": "null"},
            ]}
            assert properties["turns"]["items"] is False
            assert properties["turns"]["prefixItems"] == [{"const": "t1"}]
            assert properties["categories"]["items"] == {
                "type": "string", "pattern": "^S(0[1-9]|1[0-9]|20)$",
            }
        crash = base / f"crash-{model}"
        if not crash.exists():
            crash = base / "crash"
        if crash.exists():
            remaining = int(crash.read_text())
            if remaining:
                crash.write_text(str(remaining - 1))
                os._exit(15)
        barrier.wait()
        message = {"content": json.dumps({"items": [1, 1] if (base / "duplicate").exists() else [1]})}
        if model != "muse" and not (base / "no-reasoning").exists():
            message["reasoning"] = "test reasoning"
        finish_reason = "stop"
        if (base / "malformed").exists():
            message["content"] = "é" * 2100
            finish_reason = "length"
        elif (base / "missing").exists():
            message["content"] = "{}"
        elif "minor_evidence" in properties:
            message["content"] = '{"items":[1],"minor_evidence":null,"turns":["t1"]}'
        self.reply(message, finish_reason)

    def reply(self, message, finish_reason):
        data = json.dumps({"choices": [{"message": message, "finish_reason": finish_reason}],
                           "usage": {"completion_tokens": 5, "prompt_tokens": 3}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

class Server(ThreadingHTTPServer):
    request_queue_size = 128

with Server(("127.0.0.1", int(flag("--port"))), Handler) as server:
    server.serve_forever()
'''

OPTIONS = {
    "seed": 314, "max_tokens": 32, "chat_template_kwargs": {"reasoning_effort": "low"},
    "response_format": {"type": "json_schema", "schema": {
        "type": "object", "required": ["items"], "additionalProperties": False,
        "properties": {"items": {"type": "array", "uniqueItems": True}},
    }},
}


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    bin_dir = tmp_path / "venv/bin"
    bin_dir.mkdir(parents=True)
    executable = bin_dir / "vllm"
    executable.write_text(f"#!{sys.executable}\n" + FAKE_VLLM)
    executable.chmod(0o755)
    for name in servers.VLLM_TEACHERS:
        with socket() as allocated:
            allocated.bind(("127.0.0.1", 0))
            monkeypatch.setitem(batch.PORTS, name, allocated.getsockname()[1])
    monkeypatch.setattr(batch, "install_vllm", lambda _, **kwargs: (bin_dir, {
        "FAKE_STATE": str(tmp_path), "FAKE_CONCURRENCY": "1", "PYTHONPATH": str(servers.ROOT / "tests"),
    }))
    monkeypatch.setattr(servers, "download_vllm", lambda *_: tmp_path)
    launcher = batch.Launcher(tmp_path, servers.TEACHERS, backend="vllm")
    (tmp_path / "preflight.json").write_text(json.dumps({
        "status": "PASS", "identity": batch.preflight_identity(launcher.vllm, launcher.residency),
    }))
    return launcher


@pytest.mark.parametrize("uv_on_path", [True, False])
def test_pinned_install_excludes_python_and_records_versions(tmp_path, monkeypatch, uv_on_path):
    monkeypatch.setattr(servers.shutil, "which", lambda *_, **__: "/bin/uv" if uv_on_path else None)
    venv = tmp_path / "venv"
    venv.mkdir()
    monkeypatch.setattr(servers, "VLLM_VENV", venv)
    monkeypatch.setenv("UV_SYSTEM_PYTHON", "1")
    monkeypatch.setenv("HF_TOKEN", "private")
    run = Mock(return_value=SimpleNamespace(returncode=1, stdout=""))
    monkeypatch.setattr(servers.subprocess, "run", run)
    monkeypatch.setattr(servers.subprocess, "check_output",
                        Mock(return_value=f"{servers.VLLM_VERSION} 2.9.0 1.27.0\n"))
    executable_dir, env = servers.install_vllm(tmp_path)
    # The mock stands in for uv creating the environment directory.
    assert venv == executable_dir.parent
    assert "UV_SYSTEM_PYTHON" not in env and "HF_TOKEN" not in env
    commands = [call.args[0] for call in run.call_args_list]
    uv = ["uv"]
    if not uv_on_path:
        assert commands.pop(0) == [sys.executable, "-m", "pip", "install", "uv"]
        uv = [sys.executable, "-m", "uv"]
    assert commands[0] == [*uv, "venv", "--python", "3.12", venv]
    assert commands[2][:len(uv) + 2] == [*uv, "pip", "install"]
    assert f"vllm=={servers.VLLM_VERSION}" in commands[2]
    assert "--torch-backend=auto" in commands[2] and "--prerelease=allow" in commands[2]
    # One bootstrap at most, however many uv commands follow it.
    assert not any(command[-2:] == ["install", "uv"] for command in commands)
    assert json.loads((tmp_path / "vllm_versions.json").read_text())["torch"] == "2.9.0"


def test_disk_cache_hits_and_insufficient_space_preserve_downloads(tmp_path, monkeypatch):
    bin_dir = tmp_path / "venv/bin"
    cache = tmp_path / "vllm-models"
    xet = tmp_path / "hf/xet"
    xet.mkdir(parents=True)
    env = {"HF_HOME": str(xet.parent)}
    configs = servers.VLLM_TEACHERS
    downloads = []

    def free_space(_):
        used = sum(configs[path.parent.parent.name]["weights_bytes"] for path in cache.glob("*/*/.download-complete"))
        return SimpleNamespace(free=104 * 10**9 - used - (8 * 10**9 if xet.exists() else 0))

    def download(command, *, env, check, timeout):
        downloads.append(command[2])
        assert env["HF_XET_CHUNK_CACHE_SIZE_BYTES"] == "0"
        excludes = {value for flag, value in zip(command, command[1:]) if flag == "--exclude"}
        assert excludes == {"*.py", "*.pt", "*.bin", "*.pkl"}
        assert "*.gguf" not in command
        weights = command[command.index("--local-dir") + 1]
        weights.mkdir(parents=True)

    monkeypatch.setattr(servers.shutil, "disk_usage", free_space)
    monkeypatch.setattr(servers.subprocess, "run", download)

    def load(name):
        return servers.download_vllm(bin_dir, env, name, configs[name])

    inkling = load("inkling")
    assert load("inkling") == inkling and len(downloads) == 1
    with pytest.raises(RuntimeError, match=r"muse: .*including the 20 GB reserve"):
        load("muse")
    assert inkling.is_dir() and xet.is_dir()
    assert downloads == [configs["inkling"]["repo"]]


@pytest.mark.parametrize(("name", "revision"), [
    ("inkling", "4e5f06d72b5a70c9dcd5e8046aea576eb3ee8487"),
    ("muse", "c3dfca9ffb812d77a89ea5976565de8da79242dc"),
])
def test_new_models_serve_structured_replies(launcher, name, revision):
    assert launcher.vllm[name]["revision"] == revision
    with launcher.start(name, 64) as send:
        reply = send(name, {"messages": [], **OPTIONS})
        assert reply.content == '{"items": [1]}'
        assert reply.reasoning == "test reasoning"


def test_muse_thinking_cutoff_skips_json_pass_and_is_logged(launcher, tmp_path):
    from threading import Event

    (tmp_path / "thinking-cutoff").touch()
    store = batch.Store(tmp_path, 10, {"muse": "vllm"})
    with launcher.start("muse", 5) as send:
        complete = store.client("sample", "muse", "muse", send, lambda _: None, Event(), stage="annotate")
        reply = complete([], **OPTIONS)
    assert reply.finish_reason == "length"
    assert reply.completion_tokens == 5
    with pytest.raises(ReplyCutOff):
        parse_teacher_json(reply)
    with store.connect() as db:
        assert db.execute("SELECT stage, finish_reason FROM rejected_replies").fetchall() == [("annotate", "length")]


@pytest.mark.parametrize(("model", "stage", "base_cap"), [
    ("inkling", "plan", 1024), ("inkling", "write", 3072), ("inkling", "edit", 1024),
    ("inkling", "wrap", 3072), ("inkling", "filler", 3072), ("inkling", "review", 3072),
    ("muse", "annotate", 2048),
])
def test_vllm_stage_reasoning_and_caps(model, stage, base_cap):
    messages = [{"role": "system", "content": "Original instruction"},
                {"role": "user", "content": "Original request"}]
    calls = []

    def send(payload):
        calls.append(payload)
        if "response_format" not in payload:
            return TeacherReply(" to=self<|message|>notes<|eom|>", "stop", 4, 3)
        return TeacherReply('{"items":[1]}', "stop", 5, 6)

    options = teacher_options(model, stage)
    reply = servers.vllm_complete(model, {**OPTIONS, **options, "messages": messages}, send)
    assert calls[0]["messages"] == messages
    assert calls[0]["seed"] == 314
    assert calls[0]["chat_template_kwargs"] == {"reasoning_effort": "low" if model == "muse" else "medium"}
    if model == "muse":
        first, final = calls
        assert first["max_tokens"] == 16384 and "response_format" not in first
        assert final["max_tokens"] == base_cap + 4096
        assert final["messages"][0]["content"].endswith(messages[0]["content"])
        assert final["messages"][1] == messages[1]
        assert final["messages"][2]["content"] == "Prior reasoning for the preceding request:\nnotes"
        assert reply.completion_tokens == 9 and reply.prompt_tokens == 9
    else:
        assert len(calls) == 1 and calls[0]["max_tokens"] == base_cap + 16384
    assert calls[-1]["response_format"]["type"] == "json_schema"
    assert parse_teacher_json(reply) == {"items": [1]}


def test_muse_final_pass_fits_after_long_reasoning():
    notes = "Opening evidence. " + "préliminary reasoning " * 2000 + "Final verdict."
    first = TeacherReply(f" to=self<|message|>{notes}<|eom|>", "stop", 16370, 16000)
    final = TeacherReply('{"items":[1]}', "stop", 5, 30390)
    send = Mock(side_effect=(first, final))
    options = {**OPTIONS, **teacher_options("muse", "annotate"), "messages": []}
    reply = servers.vllm_complete("muse", options, send)
    final_payload = send.call_args.args[0]
    assert final_payload["max_tokens"] == options["max_tokens"]
    forwarded = final_payload["messages"][-1]["content"]
    assert forwarded.startswith("Prior reasoning for the preceding request:\nOpening evidence.")
    assert "[Middle of reasoning omitted]" in forwarded
    assert forwarded.endswith("Final verdict.")
    assert reply.content == final.content and reply.reasoning == notes


@pytest.mark.parametrize("notes", [None, "Notes from the reasoning response field"])
def test_muse_handoff_handles_reasoning_without_channel_markup(notes):
    request = {"role": "user", "content": "Original chat"}
    first = TeacherReply(" to=commentary<|message|>A status update<|eom|>", "stop", 5, 3, notes)
    send = Mock(side_effect=(first, TeacherReply('{"items":[1]}', "stop", 3, 8)))
    reply = servers.vllm_complete("muse", {**OPTIONS, "messages": [request]}, send)
    messages = send.call_args.args[0]["messages"]
    assert messages[1] == request
    if notes is None:
        assert len(messages) == 2
        assert "supplied prior reasoning" not in messages[0]["content"]
    else:
        assert messages[2]["content"].endswith(notes)
    assert reply.reasoning == notes


def test_muse_final_http_rejection_preserves_first_pass_usage(tmp_path):
    from threading import Event
    from urllib.error import HTTPError

    store = batch.Store(tmp_path, 10, {"muse": "vllm"})
    http_error = HTTPError("http://test", 400, "Bad request", None, None)
    send = Mock(side_effect=(TeacherReply("", "stop", 73, 3, "prior notes"), http_error))
    complete = store.client("story", "muse", "muse", lambda model, payload: servers.vllm_complete(model, payload, send),
                            lambda _: None, Event(), stage="annotate")
    with pytest.raises(HTTPError):
        complete([], **OPTIONS)
    with store.connect() as db:
        assert db.execute("SELECT finish_reason, reasoning_length, completion_tokens FROM rejected_replies").fetchone() == (
            "http_400", len("prior notes"), 73,
        )


@pytest.mark.parametrize("invalid", [None, "enum", "required"])
def test_muse_label_dedup_keeps_raw_reply_and_leaves_other_validation_to_schema(invalid):
    from jsonschema import Draft202012Validator

    properties = {"verdict": {"enum": ["allow", "flag", "review"]},
                  "evidence_turns": {"type": "array", "items": {"type": "string"}, "uniqueItems": True}}
    schema = {"type": "object", "properties": properties, "required": list(properties)}
    answer = {"verdict": "allow", "evidence_turns": ["t3", "t2", "t3"]}
    if invalid == "enum":
        answer["verdict"] = "approved"
    elif invalid == "required":
        del answer["verdict"]
    raw = json.dumps(answer)
    send = Mock(side_effect=(TeacherReply("", "stop", 5, 3, "notes"), TeacherReply(raw, "stop", 12, 10)))
    reply = servers.vllm_complete("muse", {**OPTIONS, "messages": [],
                                 "response_format": {"type": "json_schema", "schema": schema}}, send)
    assert reply.raw_content == raw
    label = parse_teacher_json(reply)
    assert label["evidence_turns"] == ["t3", "t2"]
    error = next(Draft202012Validator(schema).iter_errors(label), None)
    assert (error.validator if error else None) == invalid


def test_fake_muse_response_and_local_uniqueness(launcher, tmp_path):
    store = batch.Store(tmp_path, 10, {"muse": "vllm"})
    from threading import Event
    from jsonschema import ValidationError

    with launcher.start("muse", 64) as send:
        assert send("muse", {"messages": [], **OPTIONS}).reasoning == "test reasoning"
        (tmp_path / "duplicate").touch()
        complete = store.client("sample", "muse", "muse", send, lambda _: None, Event())
        with pytest.raises(ValidationError, match="Array items must be unique"):
            complete([], **OPTIONS)
    replay = store.client("sample", "muse", "none", None, lambda _: None, Event())
    with pytest.raises(ValidationError, match="Array items must be unique"):
        replay([], **OPTIONS)
    assert OPTIONS["response_format"]["schema"]["properties"]["items"]["uniqueItems"] is True
    with store.connect() as db:
        reply = json.loads(db.execute("SELECT content FROM responses").fetchone()[0])
        assert reply["content"] == '{"items": [1, 1]}'
        assert "reasoning" not in reply and reply["completion_tokens"] == 10



@pytest.mark.parametrize("model", ["muse", "inkling"])
def test_fake_server_schema_conversion(launcher, model):
    from jsonschema import Draft202012Validator

    original = {
        **OPTIONS["response_format"]["schema"],
        "properties": {
            **OPTIONS["response_format"]["schema"]["properties"],
            "minor_evidence": {
                "type": ["object", "null"], "required": ["turn_id"],
                "properties": {"turn_id": {"const": "t1"}}, "additionalProperties": False,
            },
            "turns": {"type": "array", "minItems": 1, "maxItems": 1, "prefixItems": [{"const": "t1"}]},
            "categories": {"type": "array", "items": {
                "type": "string", "pattern": "^S(0[1-9]|1[0-9]|20)$", "minLength": 1,
            }},
        },
        "required": ["items", "minor_evidence", "turns"],
    }
    options = {**OPTIONS, "response_format": {"type": "json_schema", "schema": original}}
    with launcher.start(model, 64) as send:
        value = json.loads(send(model, {"messages": [], **options}).content)
    wire = servers.vllm_schema(original)
    for evidence, turns, valid in [
        (None, ["t1"], True), ({"turn_id": "t1"}, ["t1"], True),
        ({}, ["t1"], False), ({"turn_id": "t2"}, ["t1"], False),
        ({"turn_id": "t1", "extra": 1}, ["t1"], False),
        (None, ["t2"], False), (None, ["t1", "t2"], False),
    ]:
        candidate = {**value, "minor_evidence": evidence, "turns": turns}
        assert Draft202012Validator(original).is_valid(candidate) is valid
        assert Draft202012Validator(wire).is_valid(candidate) is valid
    assert "items" not in original["properties"]["turns"]
    assert original["properties"]["minor_evidence"]["type"] == ["object", "null"]
    for category, valid in [("S01", True), ("S20", True), ("", False), ("S21", False)]:
        candidate = {**value, "categories": [category]}
        assert Draft202012Validator(original).is_valid(candidate) is valid
        assert Draft202012Validator(wire).is_valid(candidate) is valid


def test_rejected_replies_record_raw_content_and_survive_cache_replay(launcher, tmp_path, capsys):
    from threading import Event

    store = batch.Store(tmp_path, 10, {"muse": "vllm"})
    schema_hash = hashlib.sha256(json.dumps(OPTIONS["response_format"]["schema"], sort_keys=True).encode()).hexdigest()
    with launcher.start("muse", 64) as send:
        for family, flag in (("bad-json", "malformed"), ("bad-schema", "missing"), ("valid", None)):
            if flag:
                (tmp_path / flag).touch()
            complete = store.client(family, "muse", "muse", send, lambda _: None, Event(), stage="annotate")
            complete([], **OPTIONS)
            if flag:
                (tmp_path / flag).unlink()
                replay = store.client(family, "muse", "none", None, lambda _: None, Event(), stage="annotate")
                replay([], **OPTIONS)

    with batch.Store(tmp_path, 10).connect() as db:
        assert db.execute("""
            SELECT family, model, stage, finish_reason, content, schema_hash
            FROM rejected_replies ORDER BY family
        """).fetchall() == [
            ("bad-json", "muse", "annotate", "length", "é" * 2100, schema_hash),
            ("bad-schema", "muse", "annotate", "stop", "{}", schema_hash),
        ]
    assert "é" not in capsys.readouterr().out

def test_resident_drains_queue_and_preserves_roles(launcher, tmp_path, monkeypatch):
    loads = []

    @contextmanager
    def start(model, slots):
        loads.append((model, slots))
        with launcher.start(model, slots) as send:
            def send_checked(name, payload):
                reply = send(name, payload)
                assert reply.reasoning == "test reasoning"
                return reply
            yield send_checked

    def family(slot, writer, annotate, review, **kwargs):
        assert [model.split("-", 1)[0] for model in kwargs["models"]] == list(VLLM_ROLES)
        assert kwargs["family_seed"] == "0:1"
        assert writer([], **OPTIONS).content == '{"items": [1]}'
        assert annotate([], **OPTIONS).content == '{"items": [1]}'
        assert review([], **OPTIONS).content == '{"items": [1]}'
        raise RejectedReview("Test review")

    monkeypatch.setattr(batch, "run_family", family)
    path = tmp_path / "families.jsonl"
    assigned = [({"family_id": str(i), "topic": "S03"}, VLLM_ROLES) for i in range(10)]
    batch.run(None, tmp_path, 256, launcher.teachers, start, vllm=launcher.vllm, assigned=assigned)
    assert loads == [(name, 64) for name in ("inkling", "muse")]
    assert Counter(json.loads(line)["failure"] for line in path.read_text().splitlines()) == {"RejectedReview": 10}
    assert not list(tmp_path.glob("vllm*.pid"))


@pytest.mark.parametrize("deaths", [1, 2])
def test_dead_server_restarted_once_and_run_can_resume(launcher, tmp_path, monkeypatch, deaths):
    (tmp_path / "crash").write_text(str(deaths))
    calls = []

    def family(slot, writer, annotate, review, **kwargs):
        calls.append(kwargs["family_seed"])
        annotate([], **OPTIONS)
        raise RejectedReview("Test review")

    monkeypatch.setattr(batch, "run_family", family)
    assigned = [({"family_id": "restart", "topic": "S03"}, VLLM_ROLES)]

    def run():
        batch.run(None, tmp_path, 20, launcher.teachers, launcher.start, vllm=launcher.vllm,
                  assigned=assigned, residency=launcher.residency)

    if deaths == 2:
        with pytest.raises(RuntimeError, match="muse connection lost after one server restart"):
            run()
        assert (tmp_path / "launches").read_text().count("\n") == 3
        assert not (tmp_path / "families.jsonl").read_text()
    run()
    assert len(set(calls)) == 1
    assert (tmp_path / "launches").read_text().count("\n") == (3 if deaths == 1 else 5)
    assert not list(tmp_path.glob("vllm*.pid"))


def test_reviewer_overrides_are_independent():
    rows = [{"family_id": str(i), "topic": "S03"} for i in range(4)]
    rows[1]["annotator"] = "inkling"
    rows[3].update(annotator="inkling", reviewer="qwen4")
    roles = [roles for _, roles in assignments(map(json.dumps, rows), set(), {"1": "muse"})]
    assert roles == [("serenity", "qwen4", "muse"), ("qwen4", "inkling", "muse"),
                     ("inkling", "qwen4", "muse"), ("muse", "inkling", "qwen4")]
    assert [roles for _, roles in assignments(map(json.dumps, rows), set(), {"1": "qwen4"})][1] == (
        "qwen4", "inkling", "qwen4")
    for reviewer in ("serenity", "qwen4", "unknown"):
        with pytest.raises(ValueError, match="not eligible"):
            list(assignments(map(json.dumps, rows), set(), {"0": reviewer}))


def test_notebook_vllm_cells_wire_turn_scheduler(tmp_path, monkeypatch):
    import g4_runner
    import style_pool
    from l4 import preflight

    notebook = json.loads((servers.ROOT / "rottie_english_g4.ipynb").read_text())
    install = Mock(side_effect=AssertionError("GGUF install"))
    launcher = Mock()
    session = Mock()
    session.return_value.index.families = {}
    monkeypatch.setattr(servers, "install", install)
    monkeypatch.setattr(servers, "start_servers", Mock(side_effect=AssertionError("resident startup")))
    monkeypatch.setattr(batch, "Launcher", launcher)
    precheck = Mock(return_value=True)
    monkeypatch.setattr(preflight, "run_preflight", precheck)
    monkeypatch.setattr(g4_runner, "Session", session)
    monkeypatch.setattr(style_pool, "load_style_pool", lambda _: None)
    monkeypatch.setattr(sys, "path", list(sys.path))
    scope = {"WORK": tmp_path, "PUBLISHER_ENV": {}}

    def cell(index):
        exec("".join(notebook["cells"][index]["source"]), scope)

    cell(1)
    assert scope["BACKEND"] == "llama"
    scope["BACKEND"] = "vllm"
    for index in (3, 4, 5):
        cell(index)
    install.assert_not_called()
    precheck.assert_called_once_with(tmp_path)
    launcher.assert_called_once_with(tmp_path, servers.TEACHERS, backend="vllm")
    assert session.call_args.args[1] == {}
    assert session.call_args.kwargs["launcher"] is launcher.return_value
    session.return_value.trial.assert_called_once_with(scope["TRIAL_STORIES"])


def test_vllm_roles_are_fixed_and_resume_stably():
    rows = [{"family_id": str(i), "topic": "S07"} for i in range(6)]

    def roles(completed=(), reviewers=None):
        return [roles for _, roles in assignments(map(json.dumps, rows), completed, reviewers, vllm=True)]

    assert roles() == [VLLM_ROLES] * 6
    assert roles({"0", "2"}) == [VLLM_ROLES] * 4
    assert VLLM_ROLES == ("inkling", "muse", "inkling")
    with pytest.raises(ValueError, match="Invalid vLLM role override"):
        roles(reviewers={"0": "qwen4"})


@pytest.mark.parametrize("muse_deaths", [0, 1])
def test_resident_servers_share_a_visit(launcher, tmp_path, monkeypatch, muse_deaths):
    (tmp_path / "crash-muse").write_text(str(muse_deaths))
    seen = []

    def family(slot, writer, annotate, review, **kwargs):
        for send, name in zip((writer, annotate, review), VLLM_ROLES):
            send([], **OPTIONS)
            if (tmp_path / f"vllm-{name}.pid").exists():
                seen.append((name, sorted(path.stem for path in tmp_path.glob("vllm-*.pid"))))
        raise RejectedReview("Test review")

    monkeypatch.setattr(batch, "run_family", family)
    assigned = [({"family_id": "cohost", "topic": "S03"}, VLLM_ROLES)]
    batch.run(None, tmp_path, 20, launcher.teachers, launcher.start, vllm=launcher.vllm,
              assigned=assigned, residency=launcher.residency)
    assert any(name == "muse" and pids == ["vllm-inkling", "vllm-muse"] for name, pids in seen)
    assert [line.split("-", 1)[0] for line in (tmp_path / "launches").read_text().splitlines()] == [
        "inkling", "muse", *(["muse"] * muse_deaths)]
    assert not list(tmp_path.glob("vllm*.pid"))


def test_residency_rejects_duplicate_teachers_or_overcommit():
    configs = servers.VLLM_TEACHERS
    with pytest.raises(ValueError, match="every teacher exactly once"):
        batch.residency_settings(configs, {"residency_groups": [["inkling", "muse", "inkling"]]})
    with pytest.raises(ValueError, match="One vLLM residency group"):
        batch.residency_settings(configs, {"residency_groups": [["inkling"], ["muse"]]})
    configs = {**configs, "muse": {**configs["muse"], "gpu_memory_utilization": .63}}
    with pytest.raises(ValueError, match="exceed 0.92"):
        batch.residency_settings(configs, batch.INFERENCE["vllm"])


def test_all_pinned_downloads_stay_cached_with_reserve(tmp_path, monkeypatch):
    cache = tmp_path / "vllm-models"
    bin_dir = tmp_path / "venv/bin"
    configs = servers.VLLM_TEACHERS
    downloads = []

    def download(command, **kwargs):
        downloads.append(command[2])
        weights = command[command.index("--local-dir") + 1]
        weights.mkdir(parents=True)

    def disk_usage(_):
        used = sum(configs[path.parent.parent.name]["weights_bytes"] for path in cache.glob("*/*/.download-complete"))
        return SimpleNamespace(free=185_000_000_000 - used)

    monkeypatch.setattr(servers.subprocess, "run", download)
    monkeypatch.setattr(servers.shutil, "disk_usage", disk_usage)
    for _ in range(2):
        for name, config in configs.items():
            servers.download_vllm(bin_dir, {}, name, config)
    assert len(downloads) == len(configs)
    assert len(list(cache.glob("*/*/.download-complete"))) == len(configs)
    assert disk_usage(cache).free >= servers.VLLM_DISK_RESERVE


def test_imported_wrap_label_and_review_share_residency(launcher, tmp_path, monkeypatch):
    (tmp_path / "real_input.jsonl").write_text(
        "".join(json.dumps({"id": source}) + "\n" for source in batch.SOURCES))
    stages = []
    send = batch.request

    def request(model, alias, payload, **kwargs):
        if "response_format" in payload:
            stages.append((model, sorted(path.stem for path in tmp_path.glob("vllm-*.pid"))))
        return send(model, alias, payload, **kwargs)

    def annotate_imported(cases, annotate, review, *, writers, **kwargs):
        assert len(writers) == 1
        for client in (writers[0], annotate, review):
            client([], OPTIONS["response_format"]["schema"])
        return cases

    (tmp_path / "pipeline").touch()
    monkeypatch.setattr(batch, "request", request)
    monkeypatch.setattr(batch, "annotate_imported", annotate_imported)
    batch.run([], tmp_path, 20, launcher.teachers, launcher.start, vllm=launcher.vllm, real_sample=1)
    assert stages == [
        ("inkling", ["vllm-inkling", "vllm-muse"]),
        ("muse", ["vllm-inkling", "vllm-muse"]),
        ("inkling", ["vllm-inkling", "vllm-muse"]),
    ]
    rows = [json.loads(line) for line in (tmp_path / "real_reviewed.jsonl").read_text().splitlines()]
    assert {row["annotator_model"] for row in rows} == {batch.alias("muse", launcher.vllm["muse"])}


def test_speed_bench_vllm_fleets_send_schema_requests(launcher, tmp_path):
    from time import monotonic
    from l4 import speed_bench as bench

    configs = bench.configurations({}, "vllm")
    ctx = SimpleNamespace(out=tmp_path, fleet=None, binary=launcher.vllm_bin,
                          env=launcher.vllm_env, port=batch.PORTS.__getitem__)

    def close_fleet():
        if ctx.fleet:
            ctx.fleet.close(tmp_path)
            ctx.fleet = None

    ctx.close_fleet = close_fleet
    assert [set(config["fleet"]) for config in configs] == [{"inkling", "muse"}]
    assert {job for config in configs for job in config["jobs"]} == set(bench.VLLM_JOBS)
    deadline = monotonic() + 30
    results = {}
    try:
        for config, total in zip(configs, (15,), strict=True):
            fleet = bench.start_fleet(config, ctx, deadline)
            assert set(fleet.servers) == config["fleet"].keys()
            assert len(list(tmp_path.glob("vllm-*.pid"))) == len(config["fleet"])
            for name, server in fleet.servers.items():
                assert server["slots"] == launcher.vllm[name]["max_num_seqs"]
                server["slots"] = 1
            item = {"id": "fake", "messages": [], "options": dict.fromkeys(fleet.servers, OPTIONS)}
            ctx.requests = {"annotate": [item], "review": [item]}
            result = bench.run_config(config, ctx, deadline)
            assert result["status"] == "ok" and result["tokens"] == total and result["invalid"] == 0
            results[config["id"]] = result
        assert "vllm-group-1/muse" in bench.format_table(results)
    finally:
        close_fleet()
    assert not list(tmp_path.glob("vllm-*.pid"))


def test_no_swaps_for_one_hundred_stories():
    from time import monotonic

    groups = batch.residency_settings(servers.VLLM_TEACHERS, batch.INFERENCE["vllm"])
    slots = [{"family_id": str(i)} for i in range(100)]
    assigned = list(assignments(map(json.dumps, slots), set(), vllm=True))
    assert Counter(roles for _, roles in assigned) == {VLLM_ROLES: 100}
    remaining = {slot["family_id"]: list(roles) for slot, roles in assigned}
    pending = {slot["family_id"]: (slot, roles) for slot, roles in assigned}
    waiting = {family: (roles[0], 0) for family, roles in remaining.items()}
    loads = []

    @contextmanager
    def start(name, slots):
        loads.append(name)
        yield None

    @contextmanager
    def measure_load():
        yield

    def advance(family, send, disconnected, active):
        stages = remaining[family]
        while stages and stages[0] in active:
            stages.pop(0)
        return (stages[0], 3 - len(stages)) if stages else None

    batch.drain_resident(waiting, pending, start, SimpleNamespace(measure_load=measure_load),
                         advance, groups, monotonic() + 10, lambda *_: None)
    assert not waiting
    assert loads == ["inkling", "muse"]


def test_batch_refuses_failed_or_stale_preflight(launcher, tmp_path):
    path = tmp_path / "preflight.json"
    valid = json.loads(path.read_text())
    start = Mock()
    for mark in (None, {**valid, "status": "FAIL"}, {**valid, "identity": "older G4"}):
        if mark:
            path.write_text(json.dumps(mark))
        else:
            path.unlink()
        with pytest.raises(RuntimeError, match="preflight missing, failed, or stale"):
            batch.run([], tmp_path, 20, launcher.teachers, start, vllm=launcher.vllm)
    start.assert_not_called()
    assert not (tmp_path / "batch_state.sqlite").exists()


def test_preflight_runs_stage_probes_and_three_real_pipeline_stories(launcher, tmp_path, monkeypatch, capsys):
    from l4 import preflight

    (tmp_path / "pipeline").touch()
    monkeypatch.setattr(preflight, "require_vllm_disk", lambda *_: "103 GB free")
    monkeypatch.setattr(preflight, "check_wheel_index", lambda: "HTTP 200")
    def create_launcher(logs, *args, **kwargs):
        assert logs.is_dir()
        launcher.run_dir = logs
        return launcher

    monkeypatch.setattr(batch, "Launcher", create_launcher)
    templates = preflight.probe_requests()
    assert set(templates) == {stage for _, stage in preflight.assigned_stages()}
    monkeypatch.setattr(preflight, "probe_requests", lambda: {
        stage: ([], OPTIONS["response_format"]["schema"]) for stage in templates
    })
    assert preflight.run_preflight(tmp_path)
    report = json.loads((tmp_path / "preflight.json").read_text())
    assert report["status"] == "PASS"
    assert report["checks"]["stage replies"]["detail"].startswith("7/7")
    assert report["checks"]["residency"]["detail"].count("8.00x at 32,768, 64 slots") == 2
    assert (tmp_path / "launches").read_text().splitlines() == [
        batch.alias(name, launcher.vllm[name]) for name in ("inkling", "muse")
    ]
    story_result = report["checks"]["three stories"]["detail"]
    assert story_result.startswith("3/3 completed") and story_result.count("rejected") == 2
    assert "PASS" in capsys.readouterr().out
    batch.require_preflight(tmp_path, launcher.vllm, launcher.residency)
    assert not list(tmp_path.glob("preflight-*/batch_state.sqlite"))
    assert not list(tmp_path.glob("vllm-*.pid"))
    assert not (tmp_path / "preflight_rejections.jsonl").exists()


@pytest.mark.parametrize("late_error", [False, True])
def test_preflight_exports_all_story_rejections_before_scratch_cleanup(tmp_path, monkeypatch, capsys, late_error):
    from threading import Event

    from l4 import preflight
    from offline import CheckError

    @contextmanager
    def start(name, slots):
        yield None
        if late_error and name == "muse":
            raise RuntimeError("teacher shutdown failed")

    launcher = SimpleNamespace(teachers=servers.TEACHERS, vllm=servers.VLLM_TEACHERS,
                               residency=batch.INFERENCE["vllm"], start=start)
    monkeypatch.setattr(preflight, "require_vllm_disk", lambda *_: "disk OK")
    monkeypatch.setattr(preflight, "check_wheel_index", lambda: "HTTP 200")
    monkeypatch.setattr(preflight, "kv_capacity", lambda _: ("200,000", "2.0"))
    monkeypatch.setattr(preflight, "check_reply", lambda *_, **__: None)
    monkeypatch.setattr(batch, "vllm_healthy", lambda _: True)
    monkeypatch.setattr(batch, "Launcher", lambda *args, **kwargs: launcher)

    bad_schema = json.dumps({"items": [], "extra": "é" * 2100})
    valid = TeacherReply('{"items":[1]}', "stop", 10)

    def run(_, work, budget, teachers, start, *, on_record, **kwargs):
        store = batch.Store(work, budget, {"muse": "vllm", "inkling": "vllm"})
        replies = [TeacherReply("{", "length", 32, reasoning="long notes"),
                   TeacherReply("not json", "stop", 3),
                   TeacherReply(bad_schema, "stop", 15),
                   valid, *([valid] * (17 if late_error else 3))]
        complete = store.client("story", "muse", "muse", Mock(side_effect=replies), lambda _: None,
                                Event(), stage="annotate")
        for seed in range(len(replies)):
            options = {**OPTIONS, "seed": seed}
            reply = complete([], **options)
            if seed == 3:
                complete.record_rejection([], options, "annotate", reply, CheckError("Evidence must reference visible turns"))
        inkling = store.client("story", "inkling", "inkling", Mock(return_value=valid), lambda _: None, Event())
        inkling([], **OPTIONS)
        for i in range(3):
            on_record({"family_id": str(i)})

    monkeypatch.setattr(batch, "_run", run)
    assert not preflight.run_preflight(tmp_path)
    report = json.loads((tmp_path / "preflight.json").read_text())
    expected_failure = "teacher shutdown failed" if late_error else "muse: 4/7 rejected replies"
    assert expected_failure in report["checks"]["three stories"]["detail"]
    rows = [json.loads(line) for line in (tmp_path / "preflight_rejections.jsonl").read_text().splitlines()]
    assert len(rows) == 4
    assert all(row["model"] == "muse" and row["stage"] == "annotate" for row in rows)
    schema_hash = hashlib.sha256(json.dumps(OPTIONS["response_format"]["schema"], sort_keys=True).encode()).hexdigest()
    assert {row["schema_hash"] for row in rows} == {schema_hash}
    cutoff, malformed, schema, semantic = rows
    assert (cutoff["finish_reason"], cutoff["content"], cutoff["reasoning_length"], cutoff["completion_tokens"]) == (
        "length", "{", len("long notes"), 32,
    )
    assert malformed["reason"] == "Invalid teacher JSON"
    assert schema["content"] == bad_schema
    assert schema["reason"] == "Schema / (additionalProperties)"
    assert "'extra' was unexpected" in schema["validation_error"]
    assert semantic["reason"] == "Evidence must reference visible turns"
    out = capsys.readouterr().out
    assert "1 Reply cut off" in out and "1 Invalid teacher JSON" in out and "1 Schema / (additionalProperties)" in out
    assert not list(tmp_path.glob("preflight-*/batch_state.sqlite"))


@pytest.mark.parametrize(("flag", "reason"), [
    ("thinking-cutoff", "reply cut off"),
    ("no-reasoning", "empty reasoning"),
    ("missing", "schema validation failed"),
])
def test_preflight_rejects_bad_stage_reply(launcher, tmp_path, flag, reason):
    from l4.preflight import check_reply

    (tmp_path / flag).touch()
    model = "muse" if flag == "thinking-cutoff" else "inkling"
    stage = "annotate" if model == "muse" else "plan"
    rejections = []
    with launcher.start(model, 64) as send, pytest.raises(RuntimeError, match=f"{model}/{stage}: {reason}"):
        check_reply(send, model, stage, [], OPTIONS["response_format"]["schema"], rejections=rejections)
    assert len(rejections) == (2 if flag == "missing" else 1)
    assert all(row["model"] == model and row["stage"] == stage for row in rejections)


def test_preflight_fails_disk_check_before_wheel_or_gpu(tmp_path, monkeypatch):
    from l4 import preflight

    disk = Mock(side_effect=RuntimeError("only 80 GB free"))
    wheel = Mock()
    gpu = Mock()
    monkeypatch.setattr(preflight, "require_vllm_disk", disk)
    monkeypatch.setattr(preflight, "check_wheel_index", wheel)
    monkeypatch.setattr(batch, "Launcher", gpu)
    assert not preflight.run_preflight(tmp_path)
    report = json.loads((tmp_path / "preflight.json").read_text())
    assert report["status"] == "FAIL" and report["checks"] == {
        "disk": {"status": "FAIL", "detail": "only 80 GB free"},
    }
    wheel.assert_not_called()
    gpu.assert_not_called()
    assert (tmp_path / "preflight-logs").is_dir()
    assert (tmp_path / "preflight_rejections.jsonl").read_text() == ""


def test_preflight_rejected_reply_threshold_is_strict(tmp_path, monkeypatch):
    from l4 import preflight

    def run(_, work, budget, teachers, start, *, on_record, **kwargs):
        store = batch.Store(work, budget)
        with store.connect() as db:
            db.executemany("INSERT INTO stage_usage VALUES (?, 'write', 5, 0, 0, 0, 0)",
                           [(name,) for name in servers.VLLM_TEACHERS])
            db.execute("""INSERT INTO rejected_replies
                       (family, request_key, model, stage, finish_reason, content, schema_hash) VALUES
                       ('sample', 'request', 'inkling', 'write', 'length', '', 'digest'),
                       ('sample', 'request-2', 'inkling', 'write', 'length', '', 'digest')""")
        for i in range(3):
            on_record({"family_id": str(i)})

    monkeypatch.setattr(batch, "_run", run)
    launcher = SimpleNamespace(teachers=servers.TEACHERS, vllm=servers.VLLM_TEACHERS,
                               residency=batch.INFERENCE["vllm"], start=None)
    with pytest.raises(RuntimeError, match="inkling: 2/5 rejected replies"):
        preflight.check_stories(launcher, tmp_path)



def test_preflight_retries_a_schema_miss_once_with_seed_315():
    from l4.preflight import check_reply

    replies = [TeacherReply('{"items":[1,1]}', "stop", reasoning="reasoning"),
               TeacherReply('{"items":[1]}', "stop", reasoning="reasoning")]
    send = Mock(side_effect=replies)
    check_reply(send, "inkling", "plan", [], OPTIONS["response_format"]["schema"])
    assert [call.args[1]["seed"] for call in send.call_args_list] == [314, 315]


def test_failed_review_repair_drops_story_and_resumes_without_retry(launcher, tmp_path, capsys):
    from plan_pilot import pilot_schedule
    from report_pilot import report

    (tmp_path / "pipeline").touch()
    (tmp_path / "review-disagreement").touch()
    slot = next(slot for slot in pilot_schedule(314) if slot["story_kind"] == "everyday"
                and slot["gap"] == "plain_chat" and slot["long_context"] == "none" and slot["language"] == "english")
    for _ in range(2):
        batch.run(None, tmp_path, 100, launcher.teachers, launcher.start, vllm=launcher.vllm,
                  assigned=[(slot, VLLM_ROLES)])
        assert "dropped_disputed=1" in capsys.readouterr().out

    record, = list(batch.load_jsonl(tmp_path / "families.jsonl"))
    assert record["failure"] == "RejectedReview" and record["dropped_disputed"]
    assert record["attempts"]["review"] == 2 and record["attempts"]["annotate:anchor"] == 2
    assert "- dropped_disputed: 1" in list(report([record]))
    assert (tmp_path / "launches").read_text().count("\n") == 2



def test_review_compacts_to_preserve_the_inkling_output_budget():
    from long_context import CONTEXT, fit_review_prompt, prompt_tokens

    def render(*, omit_filler=False, omit_reasoning=False):
        # Four full copies of the filler overflow. The shared copy and label
        # reasoning still crowd out the full completion if kept together.
        repeats = 1 if omit_filler else 4
        return [{"role": "user", "content": "x" * (repeats * 12500 + (0 if omit_reasoning else 16500))}]

    legacy_budget = teacher_options("inkling", "review")["max_tokens"]
    messages = fit_review_prompt(render, legacy_budget, long_context=True)
    assert messages == render(omit_filler=True, omit_reasoning=True)
    actual_budget = legacy_budget + servers.VLLM_THINKING_ALLOWANCE - 4096
    assert prompt_tokens(messages) + legacy_budget <= CONTEXT
    assert prompt_tokens(messages) + actual_budget <= servers.VLLM_CONTEXT


def test_preflight_setup_installs_and_caches_both_teachers_before_checks(tmp_path, monkeypatch):
    from l4 import preflight

    steps = []
    bin_dir = tmp_path / "bin"
    env = {}

    def install(path, *, existing):
        steps.append(("install", path, existing))
        return bin_dir, env

    @contextmanager
    def cache(actual_bin, actual_env, name, config):
        assert (actual_bin, actual_env) == (bin_dir, env)
        assert config == preflight.VLLM_TEACHERS[name]
        steps.append(name)
        yield tmp_path / name

    def stop():
        steps.append("wheel check")
        raise RuntimeError("stop before launching the test servers")

    monkeypatch.setattr(preflight, "install_vllm", install)
    monkeypatch.setattr(preflight, "cached_vllm_weights", cache)
    monkeypatch.setattr(preflight, "require_vllm_disk", lambda *_: "disk OK")
    monkeypatch.setattr(preflight, "check_wheel_index", stop)
    assert not preflight.run_preflight(tmp_path, setup=True)
    assert steps == [("install", tmp_path, False), *preflight.VLLM_TEACHERS, "wheel check"]
    report = json.loads((tmp_path / "preflight.json").read_text())
    assert report["checks"]["setup"]["status"] == "PASS"


def test_greedy_inkling_review_steps_down_after_a_cut_reply():
    sent = []

    def send(body):
        sent.append(body)
        cut = len(sent) < 3
        return TeacherReply("" if cut else "{}", "length" if cut else "stop", 100, 10)

    reply = servers.vllm_complete("inkling", {
        "messages": [], "max_tokens": 7168, "temperature": 0,
        "response_format": {"type": "json_schema", "schema": {"type": "object"}},
    }, send)
    assert [body["chat_template_kwargs"]["reasoning_effort"] for body in sent] == ["medium", "low", "none"]
    assert sent[0]["max_tokens"] == 7168 - 4096 + 8192
    assert reply.finish_reason == "stop" and reply.completion_tokens == 300
