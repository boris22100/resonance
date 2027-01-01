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

QOBUZ_STUB = """#!/bin/bash
if [ "$1" = "-r" ]; then
  IFS= read -r email
  IFS= read -r token
  IFS= read -r disable_keyring
  IFS= read -r lyrics
  IFS= read -r directory
  IFS= read -r folder_format
  IFS= read -r quality
  if [ "$email" = "fail@example.com" ]; then echo "configuration refused"; exit 1; fi
  mkdir -p "$CONFIG_DIR/qobuz-dl"
  {
    printf '[qobuz]\\n'
    printf 'email = %s\\n' "$email"
    printf 'auth_token = %s\\n' "$token"
    printf 'app_id = 123456789\\n'
    printf 'disable_keyring = %s\\n' "$disable_keyring"
    printf 'directory = %s\\n' "$directory"
    printf 'default_quality = %s\\n' "$quality"
  } > "$CONFIG_DIR/qobuz-dl/config.ini"
  exit 0
fi
if [ "$1" = "dl" ]; then
  test -f "$CONFIG_DIR/qobuz-dl/config.ini" || exit 3
  echo "QOBUZ ARGS: $@"
  printf 'token output: %s\\n' "$(sed -n 's/^auth_token = //p' "$CONFIG_DIR/qobuz-dl/config.ini")"
  printf 'Track 1\\r 50%%\\r100%%\\n'; exit 0
fi
exit 2
"""


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """App FastAPI avec de faux CLI dans le PATH et des dossiers temporaires."""
    bin_dir, music, cfg = tmp_path / "bin", tmp_path / "music", tmp_path / "cfg"
    for d in (bin_dir, music, cfg):
        d.mkdir()
    for name, content in (("tiddl", STUB), ("qobuz-dl", QOBUZ_STUB)):
        stub = bin_dir / name
        stub.write_text(content)
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("MUSIC_ROOT", str(music))
    monkeypatch.setenv("TIDDL_PATH", str(cfg))
    monkeypatch.setenv("QOBUZ_PATH", str(cfg))
    sys.path.insert(0, str(Path(__file__).parent.parent))
    sys.modules.pop("app.main", None)
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        c.music = music
        c.qobuz_config = cfg / "qobuz-dl" / "config.ini"
        yield c


def wait_for(fn, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.2)
    raise AssertionError("délai dépassé")
