"""Tests for the speed benchmark: rebuilt requests, flag discovery, a full run against a fake llama-server,
and the Colab wrapper against a fake colab."""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

import generate_pilot
from l4 import speed_bench as sb
from test_key_messages import run_keyed
from long_context import CONTEXT, prompt_tokens

PROJECT = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).resolve().parent

FULL_HELP = """----- common params -----

-h,    --help, --usage                  print usage and exit
-fa,   --flash-attn [on|off|auto]       set Flash Attention use ('on', 'off', or 'auto', default: 'auto')
-b,    --batch-size N                   logical maximum batch size (default: 2048)
-ub,   --ubatch-size N                  physical maximum batch size (default: 512)
--cache-reuse N                         min chunk size to attempt reusing from the cache via KV shifting
--spec-type [none|draft-simple|draft-mtp|draft-dspark]
                                        type of speculative decoding to use
--spec-draft-n-max N                    number of tokens to draft (default: 16)
-md,   --model-draft FNAME              draft model for speculative decoding
-ngld, --gpu-layers-draft N             number of draft model layers in VRAM
--port PORT                             port to listen
"""
PLAIN_HELP = """-h, --help                              print usage and exit
-fa, --flash-attn                       enable flash attention
--port PORT                             port to listen
"""

FAKE_SERVER = r'''
import json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, os.environ["FAKE_TESTS_DIR"])
from fake_g4_server import answer

argv = sys.argv[1:]
if "--help" in argv:
    print(Path(os.environ["FAKE_HELP_FILE"]).read_text())
    sys.exit(0)
flag = lambda name: argv[argv.index(name) + 1]
if os.environ.get("FAKE_FAIL_ON") and os.environ["FAKE_FAIL_ON"] in argv:
    print("load_model: loading", flush=True)
    print("error: invalid value for --spec-type", file=sys.stderr, flush=True)
    sys.exit(1)
port, slots = int(flag("--port")), int(flag("-np"))
assert int(flag("-c")) == 16384 * slots and flag("--device") == "CUDA0" and flag("-ngl") == "all"
Path(os.environ["FAKE_ROOT"], f"pid-{port}").write_text(str(os.getpid()))
Path(os.environ["FAKE_ROOT"], f"argv-{port}").write_text(json.dumps(argv))
parent = os.getppid()


def watch():
    while os.getppid() == parent:
        time.sleep(0.2)
    os._exit(0)


threading.Thread(target=watch, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, result):
        data = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.send_json({"status": "ok"})

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert not os.getenv("HF_TOKEN") and not os.getenv("HF_PUSH_TOKEN")
        time.sleep(float(os.environ.get("FAKE_DELAY", "0.01")))
        effort = (request.get("chat_template_kwargs") or {}).get("reasoning_effort")
        reply = dict(choices=[dict(message=dict(content=json.dumps(answer(request))), finish_reason="stop")],
                     usage=dict(completion_tokens=20 if effort == "none" else 100))
        if "--spec-type" in argv:
            reply["timings"] = dict(draft_n=10, draft_n_accepted=7)
        self.send_json(reply)


class Server(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


Server(("127.0.0.1", port), Handler).serve_forever()
'''

FAKE_SMI = """#!/usr/bin/env bash
case "$*" in
    *compute-apps*) ;;
    *memory.used*) echo 5000 ;;
esac
"""


@pytest.fixture(scope="module")
def keyed(tmp_path_factory):
    """A real keyed family, with the requests that run_family itself sent."""
    schemas, checked = [], []
    real_validator, real_check = generate_pilot.Draft202012Validator, generate_pilot.check_context

    def validator(schema):
        schemas.append(schema)
        return real_validator(schema)

    def check(messages, tokens):
        checked.append((messages, tokens))
        return real_check(messages, tokens)

    with patch("generate_pilot.Draft202012Validator", validator), patch("generate_pilot.check_context", check):
        family, _, _, annotation = run_keyed("short", 5)
    assert len(schemas) == len(checked)
    directory = tmp_path_factory.mktemp("keyed")
    families = directory / "families.jsonl"
    families.write_text(json.dumps(family) + "\n")
    return dict(family=family, annotation=annotation, calls=list(zip(checked, schemas, strict=True)),
                families=families, directory=directory)


def test_rebuilt_requests_equal_the_ones_run_family_sent(keyed):
    built = sb.build_requests(keyed["families"], None, annotate=100, review=100, family_seed=0)
    by_messages = {json.dumps(item["messages"]): item for item in built["annotate"]}
    assert len(by_messages) == len(built["annotate"]) >= 4
    sent = keyed["annotation"].call_args_list
    assert sent
    for call in sent:
        item = by_messages[json.dumps(call.args[0])]
        # Qwen4 is not a thinking model, and the test run used no model name, so options are identical.
        assert item["options"]["qwen4"] == call.kwargs
        assert item["options"]["muse"]["max_tokens"] == 6144
        assert item["options"]["muse"]["chat_template_kwargs"] == {"reasoning_effort": "low"}
        assert {key: value for key, value in item["options"]["muse"].items()
                if key not in {"max_tokens", "chat_template_kwargs"}} == {
            key: value for key, value in call.kwargs.items() if key != "max_tokens"}
    reviews = [(messages, schema) for ((messages, _), schema) in keyed["calls"]
               if "You are checking another model's labels" in messages[0]["content"]]
    assert len(reviews) == len(built["review"]) == 1
    review = built["review"][0]
    assert review["messages"] == reviews[0][0]
    assert review["options"]["inkling"]["response_format"]["schema"] == reviews[0][1]
    options = review["options"]["inkling"]
    assert options["chat_template_kwargs"] == {"reasoning_effort": "low"} and options["temperature"] == 0
    assert options["max_tokens"] == min(7168, max(2048, int(CONTEXT - prompt_tokens(review["messages"]))))


def test_selection_is_fixed_and_limited(keyed):
    first = sb.build_requests(keyed["families"], None, annotate=2, review=1)
    second = sb.build_requests(keyed["families"], None, annotate=2, review=1)
    assert first == second and len(first["annotate"]) == 2 and len(first["review"]) == 1
    assert first["meta"]["differences"]


@pytest.mark.parametrize("name, text, mtp, dspark, flash", [
    ("full", FULL_HELP, ["--spec-type", "draft-mtp"], ["--spec-type", "draft-dspark"], ["-fa", "on"]),
    ("plain", PLAIN_HELP, None, None, ["-fa"]),
])
def test_flags_follow_the_help_text(name, text, mtp, dspark, flash):
    found = sb.find_flags(text)
    assert found["mtp"] == mtp and found["dspark"] == dspark and found["flash"] == flash
    if name == "full":
        assert found["draft_max"] == "--spec-draft-n-max" and found["draft_model"] == "-md"
        assert found["batch"] == ["-b", "2048", "-ub", "2048"] and found["cache_reuse"] == ["--cache-reuse", "256"]
    else:
        assert found["draft_max"] is None and found["batch"] is None and found["cache_reuse"] is None


def test_other_spellings_are_found():
    text = ("--mtp-speculative   use the built-in MTP head\n--draft-max N   draft length\n-md FNAME  draft model\n"
            "--dspark-model FNAME  draft for dspark\n")
    found = sb.find_flags(text)
    assert found["mtp"] == ["--mtp-speculative"] and found["draft_max"] == "--draft-max"
    assert found["dspark_model"] == "--dspark-model" and found["mentions"] == ["--dspark-model", "--mtp-speculative"]


def test_configurations_are_ordered_by_value():
    names = [config["id"] for config in sb.configurations(sb.find_flags(FULL_HELP))]
    assert names[:4] == ["baseline", "review-effort-none", "review-effort-minimal", "review-effort-low"]
    first_of = lambda prefix: next(i for i, name in enumerate(names) if name.startswith(prefix))
    assert (first_of("review-effort") < first_of("solo-inkling-16") < first_of("mtp-qwen4")
            < first_of("dspark-inkling") < first_of("newest") < first_of("cheap"))
    assert "solo-inkling-32" in names and len(names) == len(set(names))


@pytest.fixture
def machine(tmp_path, keyed):
    """A fake GPU machine: backend, cached weights, nvidia-smi, and a requests file."""
    teachers = json.loads((PROJECT / "configs/teachers.json").read_text())
    hub = tmp_path / "hf/hub"
    for teacher in teachers.values():
        snapshot = hub / ("models--" + teacher["repo"].replace("/", "--")) / "snapshots" / teacher["revision"]
        snapshot.mkdir(parents=True, exist_ok=True)
        for file in [*teacher["files"], sb.DSPARK_FILE]:
            (snapshot / file).write_text("fake")
    backend = tmp_path / "backend"
    backend.mkdir()
    (backend / "libcudart.so.12").write_text("")
    server = backend / "llama-server"
    server.write_text(f"#!{sys.executable}\n{FAKE_SERVER}")
    server.chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "nvidia-smi").write_text(FAKE_SMI)
    (bin_dir / "nvidia-smi").chmod(0o755)
    (tmp_path / "help.txt").write_text(FULL_HELP)
    root = tmp_path / "fake-root"
    root.mkdir()
    built = sb.build_requests(keyed["families"], None, annotate=4, review=2, family_seed=0)
    requests = tmp_path / "requests.json"
    requests.write_text(json.dumps(built))
    env = {key: value for key, value in os.environ.items()
           if key not in {"HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "HF_TOKEN", "HF_PUSH_TOKEN"}}
    env.update(ROTTIE_BACKEND_DIR=str(backend), HF_HOME=str(tmp_path / "hf"), FAKE_ROOT=str(root),
               FAKE_HELP_FILE=str(tmp_path / "help.txt"), FAKE_TESTS_DIR=str(TESTS),
               PATH=f"{bin_dir}:{env['PATH']}", HF_HUB_OFFLINE="1")
    return dict(env=env, requests=requests, root=root, tmp=tmp_path, built=built)


def alive(root):
    found = []
    for path in root.glob("pid-*"):
        pid = int(path.read_text())
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except FileNotFoundError:
            continue
        # A zombie is dead for our purposes.
        if state != "Z":
            found.append(pid)
    return found


def bench(machine, out, *extra, env=None):
    return subprocess.run(
        [sys.executable, str(PROJECT / "l4/speed_bench.py"), "run", "--requests", str(machine["requests"]),
         "--out", str(out), *extra], env={**machine["env"], **(env or {})},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)


ONLY = ",".join(["baseline", "review-effort-none", "review-effort-low", "solo-inkling-16", "solo-qwen4-16",
                 "mtp-qwen4-16-n2", "dspark-inkling-16-n3", "dspark-inkling-4-n3", "cheap-flash", "cheap-mps"])


def test_run_against_a_fake_server(machine):
    out = machine["tmp"] / "out"
    done = bench(machine, out, "--only", ONLY)
    assert done.returncode == 0, done.stdout
    results = json.loads((out / "results.json").read_text())["configs"]
    for name in ("baseline", "review-effort-none", "review-effort-low", "solo-inkling-16", "solo-qwen4-16",
                 "mtp-qwen4-16-n2", "dspark-inkling-16-n3", "dspark-inkling-4-n3", "cheap-flash"):
        assert results[name]["status"] == "ok", (name, results[name])
        assert results[name]["invalid"] == 0 and not results[name]["partial"], name
    base = results["baseline"]
    assert set(base["jobs"]) == {"qwen4/annotate", "muse/annotate", "inkling/review"}
    assert base["jobs"]["qwen4/annotate"]["requests"] == len(machine["built"]["annotate"])
    assert base["peak_mib"] == 5000 and base["tokens_per_request"] == 100
    # The effort reached the server, and the load of a fleet that was reused is not repeated.
    assert results["review-effort-none"]["tokens_per_request"] == 20
    assert results["review-effort-low"]["tokens_per_request"] == 100
    assert results["review-effort-none"]["setup_seconds"] < 1
    # A large batch fills its slots with copies that are not scored.
    solo = results["solo-qwen4-16"]["jobs"]["qwen4/annotate"]
    assert solo["requests"] == 16 and len(solo["replies"]) == len(machine["built"]["annotate"])
    # Names came from the help text.
    mtp = results["mtp-qwen4-16-n2"]
    assert mtp["commands"]["qwen4"][-4:] == ["--spec-type", "draft-mtp", "--spec-draft-n-max", "2"]
    assert mtp["draft_acceptance"] == 0.7 and results["solo-qwen4-16"]["draft_acceptance"] is None
    dspark = results["dspark-inkling-16-n3"]["commands"]["inkling"][-8:]
    assert dspark[:4] == ["--spec-type", "draft-dspark", "--spec-draft-n-max", "3"] and dspark[4] == "-md"
    assert dspark[5].endswith(sb.DSPARK_FILE) and dspark[6:] == ["-ngld", "all"]
    # The extra flag goes on the best inkling setup.
    assert results["cheap-flash"]["commands"]["inkling"][-2:] == ["-fa", "on"]
    # No MPS tool here, so it is recorded as unsupported and the rest went on.
    assert results["cheap-mps"]["status"] == "unsupported" and "mps" in results["cheap-mps"]["reason"].lower()
    # The same fake answers every time, so every reply agrees with the baseline.
    table = (out / "table.txt").read_text()
    reviews, labels = len(machine["built"]["review"]), len(machine["built"]["annotate"])
    assert "reference" in table and f"inkling c {reviews}/{reviews}" in table and f"qwen4 v {labels}/{labels}" in table
    assert "4.9" in table and "0.70" in table
    assert alive(machine["root"]) == []
    # Nothing is run twice on resume.
    again = bench(machine, out, "--only", ONLY)
    assert again.returncode == 0 and "== baseline" not in again.stdout
    assert json.loads((out / "results.json").read_text())["configs"]["baseline"] == base
    shown = subprocess.run([sys.executable, str(PROJECT / "l4/speed_bench.py"), "table", "--out", str(out)],
                           stdout=subprocess.PIPE, text=True, check=True).stdout
    assert shown.splitlines()[0].startswith("configuration") and "baseline" in shown


def test_a_server_that_does_not_start_is_skipped_with_its_last_lines(machine):
    out = machine["tmp"] / "out"
    done = bench(machine, out, "--only", "dspark-inkling-16-n3,solo-qwen4-16", env={"FAKE_FAIL_ON": "draft-dspark"})
    assert done.returncode == 0, done.stdout
    results = json.loads((out / "results.json").read_text())["configs"]
    assert results["dspark-inkling-16-n3"]["status"] == "unsupported"
    assert "error: invalid value for --spec-type" in results["dspark-inkling-16-n3"]["reason"]
    assert results["solo-qwen4-16"]["status"] == "ok"
    assert alive(machine["root"]) == []


def test_help_without_speculative_options_marks_them_unsupported(machine):
    (machine["tmp"] / "help.txt").write_text(PLAIN_HELP)
    out = machine["tmp"] / "out"
    done = bench(machine, out, "--only", "mtp-qwen4-16-n2,dspark-inkling-16-n3,cheap-flash")
    assert done.returncode == 0, done.stdout
    results = json.loads((out / "results.json").read_text())["configs"]
    assert results["mtp-qwen4-16-n2"]["status"] == results["dspark-inkling-16-n3"]["status"] == "unsupported"
    assert "mtp" in results["mtp-qwen4-16-n2"]["reason"]
    assert results["cheap-flash"]["status"] == "unsupported"
    assert list(machine["root"].glob("pid-*")) == []


def test_budget_is_checked_before_a_configuration_starts(machine):
    out = machine["tmp"] / "out"
    done = bench(machine, out, "--budget-seconds", "30", "--only", "baseline,solo-inkling-16")
    assert done.returncode == 0, done.stdout
    assert "budget used" in done.stdout and list(machine["root"].glob("pid-*")) == []
    assert json.loads((out / "results.json").read_text())["configs"] == {}


def test_a_configuration_stops_at_its_time_limit_and_is_marked_partial(machine):
    out = machine["tmp"] / "out"
    started = time.monotonic()
    done = bench(machine, out, "--max-config-seconds", "4", "--only", "solo-qwen4-16,solo-inkling-16",
                 env={"FAKE_DELAY": "30"})
    assert done.returncode == 0, done.stdout
    assert time.monotonic() - started < 40
    results = json.loads((out / "results.json").read_text())["configs"]
    for name in ("solo-qwen4-16", "solo-inkling-16"):
        assert results[name]["status"] == "ok" and results[name]["partial"] and results[name]["finished"] == 0
    assert "solo-qwen4-16*" in (out / "table.txt").read_text()
    assert alive(machine["root"]) == []


@pytest.fixture
def sleeper():
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", "l4/batch_pilot.py"])
    yield process
    process.kill()
    process.wait()


def test_refuses_while_batch_pilot_runs(machine, sleeper):
    time.sleep(0.3)
    out = machine["tmp"] / "out"
    done = bench(machine, out, "--only", "baseline")
    assert done.returncode == 3 and "l4/batch_pilot.py is running" in done.stdout
    assert list(machine["root"].glob("pid-*")) == [] and not (out / "results.json").exists()
    check = subprocess.run([sys.executable, str(PROJECT / "l4/speed_bench.py"), "preflight"],
                           stdout=subprocess.PIPE, text=True)
    assert check.returncode == 3


FAKE_COLAB = r"""#!/usr/bin/env bash
set -euo pipefail
command=$1
shift
printf '%s %s\n' "$command" "$*" >> "$STATE/events"
case "$command" in
    sessions) echo pilot ;;
    upload) [[ $2 == pilot ]]; mkdir -p "$STATE/$(dirname "$4")"; cp "$3" "$STATE/$4" ;;
    download) [[ $2 == pilot ]]; cp "$STATE/$3" "$4" ;;
    exec)
        [[ $2 == pilot && $3 == --timeout ]]
        shift 4
        while [[ $1 == --env ]]; do
            if [[ $2 == ROTTIE_SPEED_ROOT=* ]]; then export "ROTTIE_SPEED_ROOT=$STATE/@{2#*=}"; else export "$2"; fi
            shift 2
        done
        [[ $1 == --file ]]
        "$PYTHON" "$2" || :
        exit 0 ;;
    *) exit 90 ;;
esac
""".replace("@{", "$" + "{")


def wrapper_env(machine, **extra):
    state = machine["tmp"] / "state"
    (state / "bin").mkdir(parents=True, exist_ok=True)
    fake = state / "bin/colab"
    fake.write_text(FAKE_COLAB)
    fake.chmod(0o755)
    env = {**machine["env"], "PATH": f"{state / 'bin'}:{machine['env']['PATH']}", "STATE": str(state),
           "PYTHON": sys.executable, "REQUESTS": str(machine["requests"]), "POLL_SECONDS": "1",
           "BUDGET_SECONDS": "120", **extra}
    return env, state


def test_wrapper_runs_the_benchmark_with_short_execs_and_never_stops_the_session(machine):
    env, state = wrapper_env(machine, ONLY="baseline,review-effort-none,solo-qwen4-16")
    out = machine["tmp"] / "wrapper-out"
    done = subprocess.run(["bash", str(PROJECT / "l4/run_speed_bench.sh"), "pilot", str(out)], env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=240)
    assert done.returncode == 0, done.stdout
    events = (state / "events").read_text().splitlines()
    assert not any(line.startswith("stop") for line in events)
    execs = [line for line in events if line.startswith("exec")]
    assert execs and all(int(line.split("--timeout ")[1].split()[0]) <= 60 for line in execs)
    assert sum("ROTTIE_SPEED_ACTION=launch" in line for line in execs) == 1
    assert sum("ROTTIE_SPEED_ACTION=poll" in line for line in execs) >= 2
    results = json.loads((out / "results.json").read_text())["configs"]
    assert set(results) == {"baseline", "review-effort-none", "solo-qwen4-16"}
    assert all(entry["status"] == "ok" for entry in results.values())
    assert "reference" in done.stdout and "review-effort-none" in done.stdout
    assert (out / "progress.log").is_file() and alive(machine["root"]) == []


def test_wrapper_stops_when_the_machine_is_busy(machine, sleeper):
    time.sleep(0.3)
    env, state = wrapper_env(machine, ONLY="baseline")
    done = subprocess.run(["bash", str(PROJECT / "l4/run_speed_bench.sh"), "pilot", str(machine["tmp"] / "o")], env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
    assert done.returncode == 2 and "refused" in done.stdout.lower() and "l4/batch_pilot.py is running" in done.stdout
    assert not any(line.startswith("stop") for line in (state / "events").read_text().splitlines())
    assert list(machine["root"].glob("pid-*")) == []


def test_wrapper_halts_a_running_benchmark_on_interrupt(machine):
    env, state = wrapper_env(machine)
    process = subprocess.Popen(["bash", str(PROJECT / "l4/run_speed_bench.sh"), "pilot", str(machine["tmp"] / "o")],
                               env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not list(machine["root"].glob("pid-*")):
            time.sleep(0.1)
        assert list(machine["root"].glob("pid-*")), "no fake server ever started"
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=60)
    finally:
        if process.poll() is None:
            process.kill()
    events = (state / "events").read_text().splitlines()
    assert any("ROTTIE_SPEED_ACTION=halt" in line for line in events)
    assert not any(line.startswith("stop") for line in events)
    deadline = time.monotonic() + 20
    while alive(machine["root"]) and time.monotonic() < deadline:
        time.sleep(0.2)
    assert alive(machine["root"]) == []
