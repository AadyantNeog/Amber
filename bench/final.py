"""The final test: every system, once, on apps nothing was tuned on.

python -m bench.final

Refuses to run unless the code and test sets are exactly what was frozen under the git tag. It can be
stopped and started again: finished answers and runs are kept, never asked for again.
"""
from __future__ import annotations

import subprocess
import sys

TAG = "frozen-v1"
FROZEN = ("amber", "bench", "judge", "matcher", "workflows")
STEPS = (
    ("bench.propose_all", "rules", "test"), ("bench.propose_all", "matcher", "test"),
    ("bench.propose_all", "rules", "test-d"), ("bench.propose_all", "matcher", "test-d"),
    ("bench.propose_all", "vlm", "test"), ("bench.propose_all", "vlm", "test-d"),
    ("bench.element_test", "test", "ask"),
    ("bench.stagehand_run", "test"), ("bench.stagehand_run", "test-d"),
    ("bench.observe_all", "test"), ("bench.observe_all", "test-d"),
    ("bench.report", "test"),
)


def changed_since_freeze() -> str:
    return subprocess.run(["git", "diff", "--stat", TAG, "--", *FROZEN], capture_output=True, text=True, check=True).stdout


def main(*only: str) -> int:
    if drift := changed_since_freeze():
        print(f"Not the frozen version:\n{drift}")
        return 1
    for step in STEPS:
        if only and step[0].split(".")[1] not in only:
            continue
        print(f"--- {' '.join(step)}", flush=True)
        for attempt in range(3):  # a failed step only repeats what it had not finished
            if subprocess.run([sys.executable, "-m", *step]).returncode == 0:
                break
        else:
            if step[0] not in ("bench.observe_all", "bench.stagehand_run"):
                print(f"{step} did not finish")
                return 1
            print(f"{step}: some cases could not be run; the report leaves them out for every system")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
