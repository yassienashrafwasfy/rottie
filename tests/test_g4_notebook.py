"""Run the Colab cells with fake executables, identity, model downloads and a persistent Hub."""

import hashlib
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from itertools import islice
from pathlib import Path
from threading import Timer
from types import ModuleType, SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile
from base64 import b64decode


PROJECT = Path(__file__).resolve().parents[1]
NOTEBOOK = PROJECT / "rottie_english_g4.ipynb"
TESTS = PROJECT / "tests"


def runtime(mode):
    import urllib.request

    cells = json.loads(NOTEBOOK.read_text())["cells"]
    scope = {}
    calls = []

    def get_secret(name):
        calls.append(name)
        assert name == "HF_PUSH_TOKEN"
        return "private-test-secret"

    def urlopen(request, *args, **kwargs):
        if getattr(request, "full_url", "") == "https://huggingface.co/api/whoami-v2":
            assert request.get_header("Authorization") == "Bearer private-test-secret"
            account = "other-account" if mode == "wrong-account" else "masterofaudio2077"
            return io.BytesIO(json.dumps({"name": account}).encode())
        return urllib_open(request, *args, **kwargs)

    def run(command, *args, **kwargs):
        if command[1:3] == ["-m", "pip"]:
            assert command[4:] == ["huggingface_hub==1.27.0", "jsonschema==4.26.0", "pyarrow", "langid"]
            assert "HF_PUSH_TOKEN" not in kwargs["env"] and "HF_TOKEN" not in kwargs["env"]
            return subprocess.CompletedProcess(command, 0)
        return subprocess_run(command, *args, **kwargs)

    colab = ModuleType("google.colab")
    colab.userdata = SimpleNamespace(get=get_secret)
    sys.modules["google.colab"] = colab
    urllib_open = urllib.request.urlopen
    subprocess_run = subprocess.run

    def cell(index):
        exec(compile("".join(cells[index]["source"]), f"{NOTEBOOK.name}:cell {index + 1}", "exec"), scope)

    with (patch.object(urllib.request, "urlopen", urlopen),
          patch.object(subprocess, "run", run),
          patch.object(shutil, "disk_usage", return_value=SimpleNamespace(free=101_000_000_000))):
        cell(1)
        scope.update(BATCH_STORIES=3, TRIAL_STORIES=4 if mode == "resume" else 3, MAX_HOURS=0.05)
        if mode in {"wrong-account", "small-gpu"}:
            try:
                cell(2)
            except AssertionError as error:
                assert calls == (["HF_PUSH_TOKEN"] if mode == "wrong-account" else [])
                print(f"{mode} refused: {error}", flush=True)
                return
            raise AssertionError(f"{mode} was not refused")
        for index in (2, 3, 4):
            cell(index)
        assert calls == ["HF_PUSH_TOKEN"]
        import g4_runner
        schedule = g4_runner.pilot_schedule
        limit = {"crash": 8, "resume": 11, "interrupt": 60}[mode]
        g4_runner.pilot_schedule = lambda *a, **kw: islice(schedule(*a, **kw), limit)
        try:
            with patch("style_pool.load_style_pool", return_value=None):
                cell(5)
        except AssertionError:
            log = scope["session"].log
            if log.exists():
                for line in log.read_text().splitlines():
                    row = json.loads(line)
                    if "failure" in row:
                        print(row, flush=True)
            raise
        session = scope["session"]
        hub = Path(os.environ["FAKE_HUB"])
        before = list((hub / "data").glob("batch-*.jsonl"))
        assert len(before) == {"crash": 0, "resume": 2, "interrupt": 4}[mode]
        if mode != "interrupt":
            assert session.cutoffs["review"] == 1, session.cutoffs
        if mode == "interrupt":
            timer = Timer(0.12, lambda: os.kill(os.getpid(), signal.SIGINT))
            timer.start()
        cell(6)
        if mode == "crash":
            failures = [row for line in session.log.read_text().splitlines()
                        if "failure" in (row := json.loads(line))]
            assert session.done == 8 and session.failed == 0 and len(session.pending) == 2, failures
            assert session.publisher.flush(6, timeout=15)
            assert scope["servers"]["inkling"].restarts == 1
            print("Outage recovered, lost upload acknowledgement reconciled, two full batches uploaded. "
                  "Simulating abrupt runtime loss with two unpublished stories.", flush=True)
            os._exit(77)
        if mode == "resume":
            failures = [row["failure_reason"] for line in session.log.read_text().splitlines()
                        if "failure" in (row := json.loads(line))]
            assert session.done == 4 and session.failed == 1, failures
            assert len(session.pending) == 1
        else:
            timer.join()
            assert session.done >= 3 and session.done + session.failed < 50
        cell(7)


class NotebookTest(unittest.TestCase):
    def test_embedded_sources(self):
        notebook = json.loads(NOTEBOOK.read_text())
        setup = "".join(notebook["cells"][3]["source"])
        encoded = setup.split("project_bundle = '", 1)[1].split("'", 1)[0]
        with ZipFile(io.BytesIO(b64decode(encoded))) as archive:
            for name in archive.namelist():
                self.assertEqual(archive.read(name), (PROJECT / name).read_bytes(), name)
            self.assertNotIn("run/", archive.namelist())

    def test_actual_cells(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            hub = root / "hub"
            (hub / "data").mkdir(parents=True)
            fake = root / "bin"
            fake.mkdir()
            shutil.copyfile(TESTS / "fake_g4_hub.py", root / "huggingface_hub.py")

            def command(name, source):
                path = fake / name
                path.write_text("#!/bin/bash\nset -eu\n" + source)
                path.chmod(0o755)

            command("nvidia-smi", """
case "$1" in
    --query-gpu=name,memory.total) echo "${FAKE_GPU:-NVIDIA RTX PRO 6000}, ${FAKE_MEMORY:-98304}";;
    --query-gpu=memory.used,memory.total) echo "61234, ${FAKE_MEMORY:-98304}";;
    --query-compute-apps=pid,used_gpu_memory)
        shopt -s nullglob  # no pid files yet means no lines, like the real nvidia-smi
        for file in "$FAKE_ROOT"/pid-*; do echo "$(cat "$file"), 14000"; done;;
    *) exit 99;;
esac
""")
            command("curl", """
[[ $* == *llama.cpp/releases/download/b13171/* ]]
while [[ $1 != -o ]]; do shift; done
touch "$2"
""")
            command("sha256sum", """
[[ $* == '--check --status' ]]
read -r digest file
[[ -f "$file" ]]
case "$file" in
    */cudart-*) [[ "$digest" == ae71fc04fd352174d58f64280ffec8fef0b082e78abab54cf32b711581878699 ]];;
    */llama-*) [[ "$digest" == cf3216ad10c759152cefae78fd99ed06c3463a0fbe0ca90d03acf237cf666742 ]];;
    *) exit 99;;
esac
""")
            command("tar", """
[[ $1 == -xzf && $3 == -C ]]
case "$2" in
    */cudart-*) mkdir -p "$4/libcudart"; touch "$4/libcudart/libcudart.so.12";;
    */llama-*)
        mkdir -p "$4/server"
        cp "$FAKE_SERVER" "$4/server/llama-server"
        sed -i '1i#!/usr/bin/env python3' "$4/server/llama-server"
        chmod +x "$4/server/llama-server";;
    *) exit 99;;
esac
""")
            env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}", "PYTHONPATH": str(root),
                   "FAKE_HUB": str(hub), "FAKE_SERVER": str(TESTS / "fake_g4_server.py"),
                   "HF_TOKEN": "wrong-account-secret", "FAKE_KEYED_CONFIGS": str(PROJECT / "configs")}

            def execute(mode, expected=0, **extra):
                cwd = root / mode
                cwd.mkdir()
                result = subprocess.run([sys.executable, __file__, mode], cwd=cwd, text=True,
                                        env={**env, **extra, "FAKE_ROOT": str(cwd)},
                                        capture_output=True, timeout=90)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                for secret in ("private-test-secret", "wrong-account-secret"):
                    self.assertNotIn(secret, result.stdout + result.stderr)
                for line in result.stdout.splitlines():
                    if any(key in line for key in ("GPU", "slots", "stories not yet", "finished |",
                                                   "Resumed", "length cut-offs", "refused", "Interrupted",
                                                   "Restarted", "Outage recovered", "Published all",
                                                   "publishes publicly")):
                        print(line, flush=True)
                return result.stdout

            from plan_pilot import KEY_MESSAGES, MECHANISMS
            from server_policy import LIBRARY

            unpaired_targets = [
                re.compile(re.sub(r"\\\{[SRO]\\\}", r"\\w+", re.escape(target)))
                for key, item in KEY_MESSAGES.items()
                if len(LIBRARY["rules"].get(MECHANISMS[key]["rule"], {})) != 2
                for target in item["target"]
            ]

            keyed_targets = [
                re.compile(re.sub(r"\\\{[SRO]\\\}", r"\\w+", re.escape(target)))
                for item in KEY_MESSAGES.values() for target in item["target"]
            ]

            def inspect():
                batches = {}
                seen = {}
                targets = {}
                label_counts = {}
                expected_counts = {}
                for path in sorted((hub / "data").glob("*.jsonl")):
                    image_file = path.name.startswith("pending_images-")
                    batch = path.name.removeprefix("pending_images-")
                    rows = [json.loads(line) for line in path.read_text().splitlines()]
                    batches.setdefault(batch, {})
                    for row in rows:
                        case_id = row["case_id"].removesuffix("-opposing")
                        family, variant = case_id.rsplit("-", 1)
                        label_counts[family] = label_counts.get(family, 0) + 1
                        self.assertEqual(row.get("config") == "pending_images", image_file)
                        split = row["split"]
                        self.assertEqual(seen.setdefault(family, (batch, split)), (batch, split))
                        self.assertEqual(batches[batch].setdefault(family, split), split)
                        visible = json.loads(row["messages"][1]["content"])
                        target = visible["turns"][-1]["text"]
                        owners = targets.setdefault(target, set())
                        owners.add(family)
                        limit = 30 if any(pattern.fullmatch(target) for pattern in keyed_targets) else 1
                        self.assertLessEqual(len(owners), limit)
                        unpaired = image_file or any(pattern.fullmatch(target) for pattern in unpaired_targets)
                        self.assertEqual(row["assessment_version"], 3)
                        if row["story_kind"] == "everyday":
                            expected_counts[family] = 1
                        else:
                            base = 3 if unpaired else 4
                            expected_counts[family] = max(expected_counts.get(family, base),
                                                          base + (variant == "evidence_removal"))
                self.assertEqual(label_counts, expected_counts)
                return batches

            execute("wrong-account")
            execute("small-gpu", FAKE_GPU="NVIDIA A100 80GB", FAKE_MEMORY="81920")
            output = execute("crash", 77, FAKE_DEATH="1", FAKE_GPU="NVIDIA RTX PRO 6000",
                             FAKE_MEMORY="98304")
            self.assertIn("starts the long run and publishes publicly", output)
            self.assertIn("Restarted inkling (1/3)", output)
            # The two shown stories may include an everyday one, which has only an anchor.
            others = output.count("\ndecisive_change [")
            self.assertEqual(output.count("\nanchor ["), 2)
            self.assertEqual(output.count("\ninvariance_control ["), others)
            removed = output.count("\nevidence_removal [")
            self.assertLessEqual(removed, others)
            self.assertEqual(output.count("  Labels:"), 2 + 2 * others + removed)
            self.assertEqual(output.count("  Review:"), 2)
            self.assertTrue((hub / "outage-simulated").exists())
            original = inspect()
            self.assertEqual(list(map(len, original.values())), [3, 3])
            hashes = {path.name: hashlib.sha256(path.read_bytes()).digest()
                      for path in (hub / "data").glob("*.jsonl")}
            output = execute("resume", FAKE_DUPLICATE="1")
            self.assertIn("Resumed 6 published stories. Next batch index 2.", output)
            self.assertIn("1 in the remainder", output)
            resumed = inspect()
            self.assertEqual(list(map(len, resumed.values())), [3, 3, 3, 1])
            self.assertEqual({name: resumed[name] for name in original}, original)
            for name, digest in hashes.items():
                self.assertEqual(hashlib.sha256((hub / "data" / name).read_bytes()).digest(), digest)
            output = execute("interrupt", FAKE_SLOW="1")
            self.assertIn("Resumed 10 published stories. Next batch index 4.", output)
            self.assertIn("Interrupted. Giving active families", output)
            self.assertGreater(len(inspect()), 4)


if __name__ == "__main__":
    runtime(sys.argv[1])
