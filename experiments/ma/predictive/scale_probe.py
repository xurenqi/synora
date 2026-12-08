"""Linux CPU scaling probe. Run python scale_probe.py from any directory."""

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path


CASES = ("rare_open", "hub_open", "hub_open_no_inhibition", "hub_last_32")


def memory_kib():
    # Linux reports both resident memory now and the process lifetime maximum.
    fields = {}
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(("VmRSS:", "VmHWM:")):
            key, value, unit = line.split()
            if unit != "kB":
                raise RuntimeError(line)
            fields[key.rstrip(":")] = int(value)
    return {"rss": fields["VmRSS"], "peak": fields["VmHWM"]}


def sample(size, case, repetitions):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from model import ResearchMA

    start_memory = memory_kib()
    start = time.perf_counter_ns()
    model = ResearchMA()
    for pair in range(size // 2):
        first = 2 * pair
        # Adjacent turns in one independent two-turn conversation. "market"
        # occurs in half the archive and every predecessor, so its outgoing
        # conditional distribution equals the background in exact arithmetic.
        model.observe(str(first), f"market bell{pair} scene{pair // 8}", now=0.0)
        model.observe(str(first + 1), f"ticket{pair} harbor{pair // 8}",
                      previous=str(first), now=0.0)
    build_ms = (time.perf_counter_ns() - start) / 1e6
    built_memory = memory_kib()

    query = f"bell{size // 2 - 1}" if case == "rare_open" else "market"
    eligible = None
    if case == "hub_last_32":
        eligible = {str(i) for i in range(max(0, size - 32), size)}
    inhibit = case != "hub_open_no_inhibition"
    durations = []
    for _ in range(repetitions):
        start = time.perf_counter_ns()
        rows = model.activate(query, now=0.0, eligible=eligible, inhibit=inhibit, limit=3)
        durations.append((time.perf_counter_ns() - start) / 1e6)
    query_memory = memory_kib()
    # After the timing and memory samples, enumerate the actual positive raw
    # scores so the archive/cohort size cannot be mistaken for this work set.
    raw_size = len(model.activate(query, now=0.0, eligible=eligible,
                                  inhibit=False, limit=size))
    return {
        "archive_size": size,
        "case": case,
        "status": "ok",
        "eligible_size": size if eligible is None else len(eligible),
        "positive_before_inhibition": raw_size,
        "build_ms": round(build_ms, 3),
        "query_ms": [round(t, 3) for t in durations],
        "median_query_ms": round(statistics.median(durations), 3),
        "returned_top3": [row["ref"] for row in rows],
        "resident_kib": {"after_import": start_memory, "after_build": built_memory,
                         "after_queries": query_memory},
    }


def cpu_model():
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            return line.partition(":")[2].strip()
    return platform.machine()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[256, 4096, 65536])
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=60.0,
                        help="Wall seconds per independent size/case process")
    parser.add_argument("--worker", choices=CASES, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if any(n < 2 or n % 2 for n in args.sizes):
        parser.error("each size must be even and at least 2")
    if args.repetitions < 1 or not 0 < args.timeout < float("inf"):
        parser.error("repetitions and timeout must be positive and finite")
    if args.worker:
        print(json.dumps(sample(args.sizes[0], args.worker, args.repetitions)))
        return

    rows = []
    for size in args.sizes:
        for case in CASES:
            command = [sys.executable, "-B", __file__, "--worker", case,
                       "--sizes", str(size), "--repetitions", str(args.repetitions)]
            try:
                worker = subprocess.run(command, text=True, capture_output=True,
                                        check=True, timeout=args.timeout,
                                        env={**os.environ, "PYTHONHASHSEED": "0"})
            except subprocess.TimeoutExpired:
                rows.append({"archive_size": size, "case": case, "status": "timeout"})
            except subprocess.CalledProcessError as error:
                raise RuntimeError(error.stderr) from error
            else:
                rows.append(json.loads(worker.stdout))
    print(json.dumps({
        "python": platform.python_version(),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "cpu": cpu_model(),
        "repetitions": args.repetitions,
        "worker_timeout_seconds": args.timeout,
        "design": "Fresh serial Linux process per row. The same query is repeated, including "
                  "the first call, with default model parameters, two hops, limit 3 and no "
                  "external score threshold. Only hub_last_32 restricts the output cohort. "
                  "Queries use the full learned graph. All observations have timestamp zero. "
                  "Timing uses wall clock. Memory is process RSS and high-water RSS, including "
                  "the interpreter and allocator. No allocation tracer or warm-up. "
                  "An extra untruncated query without inhibition after both measurements "
                  "counts actual positive raw candidates.",
        "rows": rows,
    }, indent=2))


if __name__ == "__main__":
    main()
