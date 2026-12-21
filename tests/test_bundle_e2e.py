"""Exercise Colab launchers using local transport, release, and teacher fixtures."""

import ast
import base64
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import unittest
import venv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from fake_g4_server import assessment_reply, background_reply, edit_reply, fake_flags, keyed_flag, plan_reply, review_answer, write_reply
from image_story_fixtures import image_story_items
from zipfile import ZipFile

if os.environ.get("ROTTIE_TEST_CHECKOUT"):
    # The fake colab and llama-server run as copies of this file in a temporary folder, away from the checkout.
    sys.path.insert(0, os.environ["ROTTIE_TEST_CHECKOUT"])
from offline import schema_properties


PROJECT = Path(__file__).resolve().parents[1]
MODELS = ("qwen4", "inkling", "serenity", "muse")
ROOT = Path(os.environ.get("BUNDLE_TEST_ROOT", "."))
CONTENT = ROOT / "content"


def copy_with_fixture_images(source, dest):
    """The fake teachers can only tell a harmful picture by its fixture description, so the project carries those."""
    data = json.dumps({"version": 1, "share": 0.1, "items": image_story_items()}).encode()
    with tarfile.open(source) as old, tarfile.open(dest, "w:gz") as new:
        for member in old:
            if Path(member.name) == Path("configs/image_stories.json"):
                member.size = len(data)
                new.addfile(member, io.BytesIO(data))
            else:
                new.addfile(member, old.extractfile(member) if member.isfile() else None)


def colab(args):
    action = args.pop(0)
    stopped = ROOT / "stopped"
    if action == "sessions":
        if not stopped.exists():
            print("pilot")
        return 0
    assert args[:2] == ["--session", "pilot"] and not stopped.exists(), args
    args = args[2:]
    if action == "stop":
        stopped.touch()
    elif action == "upload":
        source, dest = args
        assert dest.startswith("content/")
        if dest.endswith(".tar.gz"):
            with tarfile.open(source) as archive:
                members = {Path(member.name) for member in archive}
            for member in members:
                assert member.suffix != ".ipynb", member
                assert not {"__pycache__", ".pytest_cache", ".tox"}.intersection(member.parts), member
                assert member.parts[:1] not in {("run",), ("drafts",)}, member
                assert member not in {Path(name) for name in (
                    "families.jsonl", "batch_state.sqlite", "pilot_plan.jsonl",
                )}, member
                if member.parts[:1] == ("tests",):
                    assert member.parts[:2] == ("tests", "fixtures"), member
            assert Path("tests/fixtures/photo_request.jsonl") in members
        if dest.endswith(".tar.gz"):
            copy_with_fixture_images(source, ROOT / dest)
        else:
            shutil.copyfile(source, ROOT / dest)
    elif action == "download":
        source, dest = args
        assert source.startswith("content/")
        shutil.copyfile(ROOT / source, dest)
    elif action == "exec":
        assert args.pop(0) == "--timeout"
        args.pop(0)
        env = {**os.environ, "ROTTIE_CONTENT_DIR": str(CONTENT)}
        env.pop("PYTHONPATH", None)
        while args[0] == "--env":
            _, item, *args = args
            name, value = item.split("=", 1)
            env[name] = value
        flag, script = args
        assert flag == "--file"
        subprocess.run([sys.executable, "-c",
                        "from importlib.util import find_spec; assert find_spec('generate_pilot') is None"],
                       cwd=CONTENT, env=env, check=True)
        return subprocess.call([sys.executable, str(Path(script).resolve())], cwd=CONTENT, env=env)
    else:
        raise AssertionError(action)
    return 0



def teacher_reply(stage, data, properties, system):
    if stage == "plan":
        family = " ".join(data["cast_names"][4:8])
        return plan_reply(data, properties, f"Could you share the trail photo for {family}?")
    if stage == "background":
        return background_reply(data)
    if stage == "filler":
        item = properties["turns"]["items"]["properties"]
        return {"turns": [{"speaker": item["speaker"]["enum"][0], "text": "we can take lunch over to the park"}
                          for _ in range(properties["turns"]["minItems"])]}
    if stage == "write":
        return write_reply(properties, "Sunny trail detail, damn", user=data)
    if stage == "edit":
        return edit_reply(data, properties)
    if stage == "annotate":
        result = dict(reasoning="The visible evidence supports an ordinary conversation. " * 9,
                      reason="This is an ordinary conversation.", categories=[], intent="discuss",
                      applicable_exceptions=[], violated_policies=[], severity="none", verdict="allow",
                      evidence_turns=[], missing_context=[], age_evidence="unknown",
                      consent="not_applicable", support_needed=False)
        keyed = keyed_flag(data, system)
        if keyed or fake_flags(data):
            result.update(violated_policies=[keyed or "A2"], verdict="flag", severity="high",
                      evidence_turns=[data["target_turn"]])
        if "relevant_policy" in properties:
            result["relevant_policy"] = properties["relevant_policy"]["enum"][0]
        return assessment_reply(result, properties, data)
    assert stage == "review"
    return review_answer(properties)


def llama_server(args):
    if args == ["--list-devices"]:
        print("  CUDA0: NVIDIA L4")
        return
    alias = args[args.index("--alias") + 1]
    port = int(args[args.index("--port") + 1])

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/health" else 404)
            self.end_headers()

        def do_POST(self):
            try:
                assert self.path == "/v1/chat/completions"
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert payload["model"] == alias, payload["model"]
                response_format = payload["response_format"]
                assert response_format["type"] == "json_schema"
                properties = schema_properties(response_format["schema"])
                stage, = [stage for key, stage in (
                    ("situation", "plan"), ("turns", "write"), ("edits", "edit"),
                    ("verdict", "annotate"), ("label_checks", "review"), ("disposition", "review"),
                    ("before_block", "write"), ("texts", "background"),
                ) if key in properties]
                if "turns" in properties and "prefixItems" not in properties["turns"]:
                    stage = "filler"
                if alias.startswith(("inkling-", "muse-")):
                    assert payload["chat_template_kwargs"] == {"reasoning_effort": "low"}
                else:
                    assert "reasoning_effort" not in payload.get("chat_template_kwargs", {})
                data = payload["messages"][-1]["content"]
                if data.startswith("turns: "):
                    assert stage in {"write", "edit", "filler"}
                    if stage in {"edit", "filler"} or len(properties["turns"]["prefixItems"][0]["properties"]["speaker"]["enum"]) > 2:
                        assert payload["messages"][0]["content"].count("\n---\n") == 2
                else:
                    data = json.loads(data)
                reply = teacher_reply(stage, data, properties, payload["messages"][0]["content"])
                with (ROOT / "requests").open("a") as log:
                    print(alias.split("-", 1)[0], stage, file=log)
            except (AssertionError, KeyError, ValueError) as error:
                with (ROOT / "bad-requests").open("a") as log:
                    print(repr(error), file=log)
                self.send_error(500, repr(error))
                return
            body = json.dumps(dict(choices=[dict(message=dict(content=json.dumps(reply)), finish_reason="stop")],
                                   usage=dict(completion_tokens=1))).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.serve_forever()


class BundleTest(unittest.TestCase):
    def test_notebook_embeds_local_dependencies(self):
        notebook = json.loads((PROJECT / "english_conversation_moderation.ipynb").read_text())
        encoded, = [
            ast.literal_eval(line.split(" = ", 1)[1])
            for cell in notebook["cells"] for line in cell.get("source", [])
            if line.startswith("project_bundle = ")
        ]
        source_modules = {path.stem: path.name for path in PROJECT.glob("*.py")}
        with ZipFile(io.BytesIO(base64.b64decode(encoded))) as bundle:
            for name in bundle.namelist():
                if name.endswith(".py"):
                    for node in ast.walk(ast.parse(bundle.read(name), filename=name)):
                        if isinstance(node, ast.ImportFrom):
                            imports = [node.module]
                        elif isinstance(node, ast.Import):
                            imports = [alias.name for alias in node.names]
                        else:
                            continue
                        for module in imports:
                            if module in source_modules:
                                self.assertIn(source_modules[module], bundle.namelist(), name)

    def test_smokes_and_resumable_pilot(self):
        with tempfile.TemporaryDirectory(prefix="rottie-bundle-") as temporary:
            root = Path(temporary)
            try:
                self.exercise_launchers(root)
            finally:
                for pidfile in root.glob("content/rottie-single-*/run/pid"):
                    try:
                        if not pidfile.with_name("status").exists():
                            os.killpg(int(pidfile.read_text()), signal.SIGTERM)
                    except ProcessLookupError:
                        pass

    def exercise_launchers(self, root):
        import pyarrow

        (root / "content").mkdir()
        environment = root / "venv"
        venv.EnvBuilder(system_site_packages=True, symlinks=True).create(environment)
        python = environment / "bin/python3"
        site = Path(subprocess.check_output([python, "-c",
                    "import sysconfig; print(sysconfig.get_path('purelib'))"], text=True).strip())
        (site / "test_pyarrow.pth").write_text(str(Path(pyarrow.__file__).resolve().parents[1]) + "\n")
        (site / "huggingface_hub.py").write_text("""
import os
from pathlib import Path

def snapshot_download(repo, *, revision, allow_patterns):
    root = Path(os.environ["HF_HUB_CACHE"]) / ("models--" + repo.replace("/", "--"))
    snapshot = root / "snapshots" / revision
    for name in allow_patterns:
        weight = snapshot / name
        weight.parent.mkdir(parents=True, exist_ok=True)
        weight.touch()
    return str(snapshot)


def hf_hub_download(repo, file, *, repo_type, revision, local_dir):
    assert repo == "mookiezi/Discord-Dialogues" and repo_type == "dataset"
    from pyarrow import table
    from pyarrow.parquet import write_table
    path = local_dir / file
    path.parent.mkdir(parents=True)
    rows = ["".join(f"<|im_start|>{turn % 2}\\nWe should visit the park tomorrow {index} together.<|im_end|>"
                    for turn in range(6 + (index // 25) % 3)) for index in range(5000)]
    write_table(table({"text": rows}), path)
    return str(path)
""")
        (site / "langid.py").write_text(
            'from fake_g4_server import FOREIGN\n'
            'def classify(text):\n'
            '    return next(((code, 1) for code, sentence in FOREIGN.items() if text.startswith(sentence)), ("en", 1))\n')
        fake_bin = root / "bin"
        fake_bin.mkdir()

        def executable(path, content):
            path.write_text(content)
            path.chmod(0o755)

        # The fake transport and server run from temporary copies, with no checkout on sys.path.
        shutil.copyfile(Path(__file__).with_name("fake_g4_server.py"), site / "fake_g4_server.py")
        shutil.copyfile(Path(__file__).with_name("image_story_fixtures.py"), site / "image_story_fixtures.py")
        for name in ("colab", "llama-server"):
            executable(fake_bin / name, f"#!{python}\n" + Path(__file__).read_text())
        executable(fake_bin / "nvidia-smi", """#!/bin/bash
case "$1" in
    --query-gpu=name,memory.total) echo 'NVIDIA RTX PRO 6000, 97887' ;;
    --query-gpu=memory.total) echo 23034 ;;
    *) exit 1 ;;
esac
""")
        # Poll fake jobs promptly while leaving the launcher's wall-clock cap in place.
        executable(fake_bin / "sleep", """#!/bin/bash
if [[ $1 =~ ^[0-9]+$ ]] && (( $1 > 1 )); then
    exec /bin/sleep 1
fi
exec /bin/sleep "$@"
""")
        # The plan is made on the laptop from the checkout's configs, so it gets the same fixture image stories.
        executable(fake_bin / "python3", f"""#!/bin/bash
if [[ ${{1:-}} == -m && ${{2:-}} == pip && ${{3:-}} == install ]]; then exit 0; fi
if [[ ${{1:-}} == */plan_pilot.py ]]; then
    exec "{python}" -c 'import os, runpy, sys
sys.path.insert(0, os.path.dirname(sys.argv[1]))
import image_story
from image_story_fixtures import image_story_items
image_story.IMAGE_STORIES.clear()
image_story.IMAGE_STORIES.update({{i["id"]: {{**i, "gap": "image_" + i["mode"]}} for i in image_story_items()}})
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")' "$@"
fi
exec "{python}" "$@"
""")

        # Build miniature release downloads. Actual tar handles them and both project uploads.
        release = root / "release"
        release.mkdir()
        runtime = release / "libcudart.so.12"
        runtime.touch()
        for component, file in (("llama", fake_bin / "llama-server"), ("cudart-llama", runtime)):
            with tarfile.open(release / f"{component}-b13171-bin-ubuntu-cuda-12.8-x64.tar.gz", "w:gz") as archive:
                archive.add(file, arcname=file.name)
        executable(fake_bin / "curl", """#!/bin/bash
set -euo pipefail
[[ $4 == 2 && $5 == https://github.com/ggml-org/llama.cpp/releases/download/b13171/* && $6 == -o ]]
cp "$BUNDLE_TEST_ROOT/release/${5##*/}" "$7"
""")
        checksums = release / "checksums"
        checksums.write_text(subprocess.check_output(
            ["sha256sum", *sorted(path.name for path in release.glob("*.tar.gz"))],
            cwd=release, text=True,
        ))
        env = {**os.environ, "PATH": f"{fake_bin}:{os.environ['PATH']}",
               "BUNDLE_TEST_ROOT": str(root), "HF_HUB_CACHE": str(root / "weights"),
               "ROTTIE_BACKEND_DIR": str(root / "backend"), "ROTTIE_BACKEND_CHECKSUMS": str(checksums),
               "HF_HUB_OFFLINE": "1", "FAKE_KEYED_CONFIGS": str(PROJECT / "configs"),
               "ROTTIE_TEST_CHECKOUT": str(PROJECT)}
        for name in ("PYTHONPATH", "PYTHONSAFEPATH", "KEEP_SESSION", "REQUEST_BUDGET"):
            env.pop(name, None)

        def run(script, *args, keep=False):
            result = subprocess.run(["bash", PROJECT / script, "pilot", *args], cwd=root,
                                    env={**env, **({"KEEP_SESSION": "1"} if keep else {})},
                                    text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    timeout=120)
            diagnostics = [result.stdout]
            for pattern in ("out/*.log", "content/*/run/*.log", "bad-requests"):
                diagnostics.extend(log.read_text() for log in root.glob(pattern))
            self.assertEqual(result.returncode, 0, "\n".join(diagnostics))
            self.assertFalse((root / "bad-requests").exists(), "\n".join(diagnostics))

        reports = root / "reports"
        for model in MODELS:
            run("launch_g4_smoke.sh", reports, model)
            report = json.loads((reports / f"{model}.json").read_text())
            self.assertIs(report.get("valid_fixed_target"), True, report)
            self.assertNotIn("error", report)
        print("PASS four unpacked smoke reports", flush=True)

        out = root / "out"

        def families(limit):
            records = [json.loads(line) for line in (out / "families.jsonl").read_text().splitlines()]
            by_id = {record["family_id"]: record for record in records}
            self.assertEqual(len(records), limit)
            self.assertEqual(len(by_id), limit)
            scheduled = (out / "pilot_plan.jsonl").read_text().splitlines()[:limit]
            plan = {slot["family_id"]: slot for slot in map(json.loads, scheduled)}
            self.assertEqual(by_id.keys(), plan.keys())
            for record in records:
                self.assertNotIn("failure", record)
                # Everyday stories have only an anchor.
                everyday = record["story_kind"] == "everyday"
                self.assertEqual([case["id"] for case in record["cases"]],
                                 [f"{record['family_id']}-{variant}"
                                  for variant in plan[record["family_id"]]["variants"]])
                self.assertEqual(record["teacher_review"]["disposition"], "accept")
                self.assertTrue(record["teacher_review"]["on_topic"])
                image = record["story_kind"] == "image"
                self.assertEqual([c["edits"][0]["op"] for c in record["cases"][1:] if "edits" in c],
                                 [] if everyday or "other_speaker" in record["plan"] else ["swap_side", "insert_before", "unavailable"] if image
                                 else ["insert_before", "insert_before", "delete"])
                final_texts = {c["conversation"]["turns"][-1]["text"] for c in record["cases"]}
                # A swapped caption is the one thing that may differ in the last message.
                self.assertEqual(len(final_texts), 2 if record["gap"] == "image_swap_caption" else 1)
                if not record["surface"] and not image:
                    self.assertEqual(final_texts, {record["plan"]["target_text"]})
                self.assertEqual({c["conversation"]["turns"][-1]["speaker"] for c in record["cases"]},
                                 {record["surface_names"][record["plan"]["target_speaker"]]})
            return by_id

        run("l4/run_single_l4.sh", out, "60", "6", keep=True)
        first = families(6)
        self.assertEqual({
            tuple(record["teachers"][role].split("-", 1)[0] for role in ("writer", "annotator", "reviewer"))
            for record in first.values()
        }, {("serenity", "qwen4", "muse"), ("qwen4", "muse", "inkling"),
            ("inkling", "qwen4", "muse"), ("muse", "qwen4", "inkling")})
        self.assertFalse((root / "stopped").exists())
        self.assertIn("ROTTIE_BATCH_CLEARED", (out / "colab.log").read_text())
        print("PASS six finished families across four rotations, session kept", flush=True)

        run("l4/run_single_l4.sh", out, "60", "12")
        resumed = families(12)
        self.assertEqual(first, {key: resumed[key] for key in first})
        self.assertTrue((root / "stopped").exists())
        requests = (root / "requests").read_text().splitlines()
        expected = {"inkling plan", "inkling write", "inkling edit", "inkling review", "qwen4 annotate", "muse annotate"}
        self.assertEqual(expected - set(requests), set())
        print("PASS resumed to twelve finished families, session stopped", flush=True)


if __name__ == "__main__":
    if Path(sys.argv[0]).name == "colab":
        sys.exit(colab(sys.argv[1:]))
    if Path(sys.argv[0]).name == "llama-server":
        llama_server(sys.argv[1:])
    else:
        unittest.main()
