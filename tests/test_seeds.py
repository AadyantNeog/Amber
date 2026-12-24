"""Seeds are published with the repo, so they must not carry the keys an app generated for itself."""
import io
import re
import tarfile

import pytest

from bench.apps.catalog import APPS
from bench.apps.data import load_seed


@pytest.mark.parametrize("name", APPS)
def test_seed_has_no_private_keys(name):
    with tarfile.open(fileobj=io.BytesIO(load_seed(APPS[name]))) as tar:
        files = [m for m in tar if m.isreg()]
        assert files
        for m in files:
            assert not re.search(r"\.pem$|/\.secret$|ssh_host|app\.ini$", m.name), m.name
            assert b"PRIVATE KEY" not in tar.extractfile(m).read(), m.name
