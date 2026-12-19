import re
import subprocess
import sys
from pathlib import Path

from conftest import wait_for


def login(c):
    c.post("/api/auth/login")
    url = wait_for(lambda: c.get("/api/auth").json()["login"]["url"])
    wait_for(lambda: c.get("/api/auth").json()["logged_in"])
    return url


def test_health(client):
    assert client.get("/api/health").json() == {"ok": True}


def test_download_requires_login(client):
    assert client.post("/api/downloads", json={"urls": ["album/1"]}).status_code == 401


def test_login_flow_exposes_tidal_link(client):
    assert login(client) == "https://link.tidal.com/ABCDE"
    assert client.get("/api/auth").json()["user_id"] == "42"


def test_logout(client):
    login(client)
    assert client.post("/api/auth/logout").json()["logged_in"] is False


def test_fs_rejects_traversal(client):
    for bad in ("../etc", "a/../../etc", "/../.."):
        r = client.get("/api/fs", params={"path": bad})
        assert r.status_code in (400, 404) and "etc" not in r.text.lower().replace("introuvable", "")


def test_mkdir_and_list(client):
    assert client.post("/api/fs/mkdir", json={"path": "", "name": "Jazz"}).status_code == 200
    d = client.get("/api/fs").json()
    assert d["dirs"] == ["Jazz"] and d["parent"] is None
    assert client.get("/api/fs", params={"path": "Jazz"}).json()["parent"] == ""


def test_mkdir_rejects_bad_names(client):
    for name in ("..", "a/b", "", "x" * 101):
        assert client.post("/api/fs/mkdir", json={"path": "", "name": name}).status_code == 400


def test_download_validation(client):
    login(client)
    for bad in ("https://evil.com/album/1", "album/1; rm -rf /", "$(id)"):
        assert client.post("/api/downloads", json={"urls": [bad]}).status_code == 400
    assert client.post("/api/downloads", json={"urls": ["album/1"], "quality": "ultra"}).status_code == 400
    assert client.post("/api/downloads", json={"urls": ["album/1"], "path": "../.."}).status_code == 400


def test_download_runs_with_expected_args(client):
    login(client)
    jid = client.post("/api/downloads", json={
        "urls": ["https://tidal.com/album/35723170"], "quality": "max", "path": "Jazz", "threads": 99,
    }).json()["id"]
    job = wait_for(lambda: (j := client.get(f"/api/downloads/{jid}").json())["status"] != "running" and j)
    assert job["status"] == "done"
    args = job["log"][0]
    assert "-q max" in args and "-t 4" in args and f"-p {client.music}/Jazz" in args
    assert (client.music / "Jazz").is_dir()
    assert "100%" in job["log"]


def test_facebookuid_patch_is_idempotent(tmp_path):
    pkg = tmp_path / "tiddl"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "auth.py").write_text("class U:\n    facebookUid: int\n    other: str\n")
    script = Path(__file__).parent.parent / "patch_facebookuid.py"
    for _ in range(2):
        r = subprocess.run([sys.executable, str(script)], env={"PYTHONPATH": str(tmp_path)},
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    src = (pkg / "auth.py").read_text()
    assert src.count("| None = None") == 1 and re.search(r"facebookUid: int \| None = None\n", src)


def test_normalize_resource():
    from app.main import normalize_resource as n
    assert n("https://tidal.com/album/dandelion/513584742") == "album/513584742"
    assert n("https://tidal.com/browse/album/35723170?u") == "album/35723170"
    assert n("https://listen.tidal.com/track/12345") == "track/12345"
    assert n("album/35723170/track/35723175") == "album/35723170"
    assert n("https://tidal.com/playlist/36ea71a8-445e-41a4-82ab-6628c581535d") == "playlist/36ea71a8-445e-41a4-82ab-6628c581535d"
    assert n("album/1; id") == "album/1"  # tout le reste est écarté : seul type/id sort
    for bad in ("https://evil.com/album/1", "album/abc", "$(id)", "ftp://tidal.com/album/1"):
        try:
            n(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_slug_url_is_passed_to_tiddl_as_type_id(client):
    login(client)
    jid = client.post("/api/downloads", json={"urls": ["https://tidal.com/album/dandelion/513584742"]}).json()["id"]
    job = wait_for(lambda: (j := client.get(f"/api/downloads/{jid}").json())["status"] != "running" and j)
    assert job["urls"] == ["album/513584742"] and "url album/513584742" in job["log"][0]
