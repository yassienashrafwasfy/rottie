import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from l4 import batch_pilot


PROJECT = Path(__file__).resolve().parents[1]


class CudaBackendTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.backend = self.root / "backend"
        self.runtime = self.backend / "cudart-llama-b13171-bin-ubuntu-cuda-12.8-x64"
        self.runtime.mkdir(parents=True)
        for name in ("libcudart", "libcublas", "libcublasLt"):
            (self.runtime / f"{name}.so.12").touch()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        server_dir = self.backend / "llama-b13171"
        server_dir.mkdir()
        self.executable(server_dir / "llama-server", """
[[ $* == --list-devices && $LD_LIBRARY_PATH == "$EXPECTED_LIBRARIES" ]] || exit 1
printf 'Available devices:\n' >&2
printf '  %s\n' "$DEVICE"
""")
        self.executable(self.bin / "nvidia-smi", """
if [[ $1 == --query-gpu=memory.total ]]; then echo 23034; else echo 'NVIDIA L4, 23034'; fi
""")
        self.env = {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "LD_LIBRARY_PATH": "/inherited/lib",
            "EXPECTED_LIBRARIES": f"{server_dir}:{self.runtime}:{self.backend}:/inherited/lib",
            "ROTTIE_BACKEND_DIR": str(self.backend),
            "ROTTIE_PILOT_ACTION": "start",
            "ROTTIE_PILOT_MODEL": "qwen4",
            "DEVICE": "CUDA0: NVIDIA L4",
        }

    def executable(self, path, script):
        path.write_text("#!/bin/bash\n" + script)
        path.chmod(0o755)

    def test_batch_launcher_requires_cuda(self):
        with patch.object(batch_pilot, "BACKEND", self.backend), patch.dict(os.environ, self.env):
            launcher = batch_pilot.Launcher(self.root, {})
            self.assertEqual(launcher.env["LD_LIBRARY_PATH"], self.env["EXPECTED_LIBRARIES"])
            with patch.dict(os.environ, DEVICE="CPU: Host"):
                with self.assertRaisesRegex(RuntimeError, "failed to list a CUDA device"):
                    batch_pilot.Launcher(self.root, {})
            (self.runtime / "libcudart.so.12").unlink()
            with self.assertRaisesRegex(RuntimeError, "libcudart.so.12 is missing"):
                batch_pilot.Launcher(self.root, {})

    def test_smoke_refuses_cpu_before_running_python(self):
        for component in ("llama", "cudart-llama"):
            (self.backend / f"{component}-b13171-bin-ubuntu-cuda-12.8-x64.tar.gz").touch()
        for command in ("sha256sum", "tar"):
            self.executable(self.bin / command, "exit 0\n")
        self.executable(self.bin / "python3", 'echo "python3 invoked"\n')
        command = ["bash", str(PROJECT / "run_g4_smoke.sh"), str(self.root)]
        for device in ("CUDA0: NVIDIA L4", "CPU: Host"):
            with self.subTest(device=device):
                result = subprocess.run(command, capture_output=True, text=True,
                                        env={**os.environ, **self.env, "DEVICE": device})
                if device.startswith("CUDA"):
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.count("python3 invoked"), 2)
                else:
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("failed to list a CUDA device", result.stderr)
                    self.assertIn("CPU: Host", result.stderr)
                    self.assertNotIn("python3 invoked", result.stdout)
