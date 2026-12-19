import os
import stat
import sys
import time
from pathlib import Path

import pytest

STUB = """#!/bin/bash
if [ "$1 $2" = "auth login" ]; then
  echo "Go to 'https://link.tidal.com/ABCDE' and complete authentication!"; sleep 1
  echo '{"token":"x","user_id":"42","country_code":"FR","expires_at":9999999999}' > "$TIDDL_PATH/auth.json"; exit 0
fi
if [ "$1 $2" = "auth logout" ]; then echo '{}' > "$TIDDL_PATH/auth.json"; exit 0; fi
if [ "$1" = "download" ]; then echo "ARGS: $@"; printf 'Track 1\\r 50%%\\r100%%\\n'; exit 0; fi
exit 2
"""


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """App FastAPI avec un faux `tiddl` dans le PATH et des dossiers temporaires."""
    bin_dir, music, cfg = tmp_path / "bin", tmp_path / "music", tmp_path / "cfg"
    for d in (bin_dir, music, cfg):
        d.mkdir()
    stub = bin_dir / "tiddl"
    stub.write_text(STUB)
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("MUSIC_ROOT", str(music))
    monkeypatch.setenv("TIDDL_PATH", str(cfg))
    sys.path.insert(0, str(Path(__file__).parent.parent))
    sys.modules.pop("app.main", None)
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        c.music = music
        yield c


def wait_for(fn, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.2)
    raise AssertionError("délai dépassé")
