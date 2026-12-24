"""Throwaway Kanboard instances, each started from the same seed database."""
from __future__ import annotations

import contextlib
import json
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.request
import uuid
from base64 import b64encode
from pathlib import Path

IMAGE = ("kanboard/kanboard:v1.2.40"
         "@sha256:b64239d46ef72650438b8895960bcbd751fe1cf9a702134ca96a19829cb82cdf")
SEED = Path(__file__).with_name("kanboard_seed.sqlite")
DATA = "/var/www/app/data"
DB = f"{DATA}/db.sqlite"
LABEL = "amber.bench=1"
LOGIN = ("admin", "admin")  # Kanboard's published default, only ever used on local throwaway copies

PROJECT = "Household"
TASKS = ["Book dentist", "Pay invoice", "Pay insurance", "Renew passport"]


def docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise RuntimeError(f"docker {args[0]} failed: {done.stderr.strip()}")
    return done.stdout.strip()


class Instance:
    def __init__(self, name: str):
        self.name = name
        self.base_url = "http://" + docker("port", name, "80/tcp").splitlines()[0]

    def wait_ready(self, seconds: float = 20) -> None:
        deadline = time.monotonic() + seconds
        while True:
            try:
                with urllib.request.urlopen(self.base_url + "/login", timeout=2) as r:
                    if r.status == 200:
                        return
            except OSError:
                pass
            if time.monotonic() > deadline:
                raise TimeoutError(f"{self.name} did not start")
            time.sleep(0.1)

    def final_database(self, folder: Path) -> Path:
        """Stop the app and copy its database out. Only the judge side of the harness uses this.

        Kanboard uses write-ahead logging: recent changes can sit in a side file, so copying
        db.sqlite alone sometimes gives stale data. Stopping first and taking the whole folder
        gives SQLite everything it needs to recover the true final state.
        """
        docker("kill", self.name)
        docker("cp", f"{self.name}:{DATA}", str(folder / "data"))
        path = folder / "data" / "db.sqlite"
        with contextlib.closing(sqlite3.connect(path)) as db:
            db.execute("pragma wal_checkpoint(truncate)").fetchall()
        return path


@contextlib.contextmanager
def instance(seed: Path | None = SEED, env: dict[str, str] | None = None):
    name = f"amber-kanboard-{uuid.uuid4().hex[:8]}"
    extra = [a for k, v in (env or {}).items() for a in ("-e", f"{k}={v}")]
    try:
        docker("create", "--name", name, "--label", LABEL, "--memory", "256m", "--cpus", "1",
               "-p", "127.0.0.1::80", *extra, IMAGE)
        if seed:
            docker("cp", str(seed), f"{name}:{DB}")
        docker("start", name)
        inst = Instance(name)
        inst.wait_ready()
        yield inst
    finally:
        subprocess.run(["docker", "rm", "-f", "-v", name], capture_output=True, timeout=60)


def build_seed() -> None:
    """Create the seed database through Kanboard's API. Rerun only to change the seed."""
    token = uuid.uuid4().hex
    with instance(seed=None, env={"API_AUTHENTICATION_TOKEN": token}) as inst:
        auth = b64encode(f"jsonrpc:{token}".encode()).decode()

        def call(method: str, **params):
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
            req = urllib.request.Request(inst.base_url + "/jsonrpc.php", body,
                                         {"Authorization": f"Basic {auth}"})
            reply = json.load(urllib.request.urlopen(req))
            if not reply.get("result"):
                raise RuntimeError(f"{method}: {reply}")
            return reply["result"]

        project = call("createProject", name=PROJECT)
        for title in TASKS:
            call("createTask", project_id=project, title=title)
        with tempfile.TemporaryDirectory() as folder:
            shutil.copyfile(inst.final_database(Path(folder)), SEED)


if __name__ == "__main__":
    build_seed()
    print(f"wrote {SEED}")
