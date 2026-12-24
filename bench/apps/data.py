"""Saved data folders: one per app on its base version, plus upgraded copies made on demand."""
from __future__ import annotations

import contextlib
import gzip
import threading
from functools import lru_cache
from pathlib import Path

from .catalog import APPS
from .common import App, instance, without_secrets

SEEDS = Path(__file__).resolve().parents[1] / "seeds"
UPGRADED = Path(__file__).resolve().parents[2] / ".cache" / "upgraded"
_making = threading.Lock()


def seed(app: App) -> str:
    with instance(app, app.base) as inst:
        app.seed(inst)
        data = gzip.compress(without_secrets(app, inst.save_data()), mtime=0)
    SEEDS.mkdir(exist_ok=True)
    (SEEDS / f"{app.name}.tar.gz").write_bytes(data)
    return f"{app.name:<9} {app.base:<8} seeded, {len(data) / 1024:.0f} KB"


def load_seed(app: App) -> bytes:
    return gzip.decompress((SEEDS / f"{app.name}.tar.gz").read_bytes())


@lru_cache(maxsize=None)
def data_for(name: str, version: str) -> bytes:
    """The app's data as this version sees it: newer versions migrate the base seed once, here, so
    that the judge compares a run with already-migrated data and not with the migration itself."""
    app = APPS[name]
    if version == app.base:
        return load_seed(app)
    path = UPGRADED / f"{name}-{version}.tar.gz"
    with _making:
        if not path.exists() or path.stat().st_mtime < (SEEDS / f"{name}.tar.gz").stat().st_mtime:
            with instance(app, version, load_seed(app)) as inst:
                data = inst.save_data()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gzip.compress(data))
    return gzip.decompress(path.read_bytes())


@contextlib.contextmanager
def running(app: App, version: str):
    """A copy of the app with its data in place, whichever way that app gets its data."""
    if app.fresh:
        with instance(app, version) as inst:
            app.seed(inst)
            yield inst
    else:
        with instance(app, version, data_for(app.name, version)) as inst:
            yield inst
