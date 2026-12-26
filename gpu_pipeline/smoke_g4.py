"""Run the pinned teacher benchmark on a Colab G4, A100 80 GB, or dedicated L4 sessions."""

import argparse
import json
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import urlopen

from huggingface_hub import snapshot_download

from offline import fixture_cases


ROOT = Path(__file__).resolve().parent


@contextmanager
def serve(llama_server, run_dir, name, model, port, *, offload=False, context_size=8192, reasoning="off", slots=1):
    weights = Path(snapshot_download(
        model["repo"], revision=model["revision"], allow_patterns=model["files"],
    ))
    alias = f"{name}-{model['revision']}"
    url = f"http://127.0.0.1:{port}"
    with (run_dir / f"{name}.server.log").open("w") as log:
        server = subprocess.Popen([
            str(llama_server.resolve()), "-m", str(weights / model["files"][0]),
            "--alias", alias, "--jinja", "--reasoning", reasoning, "-ngl", "auto" if offload else "all",
            "-np", str(slots), "-c", str(context_size),
            "--host", "127.0.0.1", "--port", str(port),
        ], stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = monotonic() + 300
            while monotonic() < deadline and server.poll() is None:
                try:
                    with urlopen(url + "/health", timeout=2) as response:
                        if response.status == 200:
                            break
                except URLError:
                    sleep(2)
            else:
                raise RuntimeError(f"{name} failed to start. See {log.name}")
            yield url + "/v1/chat/completions", alias
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llama-server", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--pilot-schedule", type=Path)
    parser.add_argument("--request-budget", type=int)
    parser.add_argument("--model", choices=("qwen4", "inkling", "serenity", "muse"))
    args = parser.parse_args()
    if args.pilot_schedule and not args.request_budget:
        parser.error("--pilot-schedule requires a request budget")
    gpu = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], text=True,
    )
    l4 = any("NVIDIA L4" in line for line in gpu.splitlines())
    if l4 and (not args.model or args.pilot_schedule):
        parser.error("L4 runs require one model per session")
    acceptable = l4
    for line in gpu.splitlines():
        name, memory = line.rsplit(",", 1)
        acceptable |= int(memory.strip()) >= 90_000 or "RTX PRO 6000" in name or ("A100" in name and int(memory.strip()) >= 79_000)
    if not acceptable:
        raise RuntimeError(f"Expected RTX PRO 6000, A100 80 GB, or NVIDIA L4, found {gpu.strip()}")
    args.run_dir.mkdir(parents=True, exist_ok=True)
    teachers = json.loads((ROOT / "configs/teachers.json").read_text(encoding="utf-8"))
    if args.pilot_schedule:
        assert any(int(line.rsplit(",", 1)[1]) >= 90_000 for line in gpu.splitlines()), (
            "Four teachers require at least 90,000 MiB GPU memory"
        )
        command = [
            sys.executable, str(ROOT / "generate_pilot.py"), str(args.pilot_schedule),
            str(args.run_dir / "families.jsonl"), "--cache", str(args.run_dir / "teachers.sqlite"),
            "--request-budget", str(args.request_budget),
        ]
        with ExitStack() as servers:
            for port, (name, teacher) in enumerate(teachers.items(), start=18690):
                endpoint, alias = servers.enter_context(
                    serve(args.llama_server, args.run_dir, name, teacher, port, context_size=16384)
                )
                command.extend((f"--{name}-endpoint", endpoint, f"--{name}-model", alias))
            subprocess.run(command, check=True)
        return

    if args.model:
        teachers = {args.model: teachers[args.model]}
    if l4 and args.model == "qwen4":
        gpu_free_mib = int(subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            text=True,
        ).splitlines()[0])
        available_kib = next(
            int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith("MemAvailable:")
        )
        available = (gpu_free_mib << 20) + (available_kib << 10)
        if available < teachers["qwen4"]["weights_bytes"] + (2 << 30):
            raise RuntimeError("This L4 session lacks RAM for the pinned Qwen4 weights and runtime buffers.")
    budget = len(fixture_cases()) * sum(model.get("role") != "writer" for model in teachers.values())
    budget += len(teachers)
    # Single-model invocations each have their own request budget.
    cache = args.run_dir / (f"benchmark-{args.model}.sqlite" if args.model else "benchmark.sqlite")
    reports = []
    failed = False
    for name, model in teachers.items():
        report = args.run_dir / f"{name}.json"
        try:
            with serve(
                args.llama_server, args.run_dir, name, model, 18690, offload=l4 and name in {"qwen4", "muse"},
            ) as (endpoint, alias):
                options = [
                    "--endpoint", endpoint, "--model", alias,
                    "--cache", str(cache), "--request-budget", str(budget),
                ]
                if model.get("role") != "writer":
                    result = subprocess.check_output(
                        [sys.executable, str(ROOT / "benchmark.py"), *options], text=True,
                    )
                writer_result = subprocess.check_output(
                    [sys.executable, str(ROOT / "writer_smoke.py"), *options], text=True,
                )
                if model.get("role") == "writer":
                    result = writer_result
                else:
                    benchmark_report = json.loads(result)
                    benchmark_report["valid_fixed_target"] = json.loads(writer_result)["valid_fixed_target"]
                    result = json.dumps(benchmark_report, indent=2) + "\n"
            status = "ok"
        except Exception as error:
            result = json.dumps({"model": name, "error": str(error)}) + "\n"
            status = "failed"
            failed = True
        report.write_text(result, encoding="utf-8")
        reports.append(f"{name}: {status} ({report})")
        print(result, flush=True)

    print("Smoke report summary:\n" + "\n".join(reports), flush=True)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
