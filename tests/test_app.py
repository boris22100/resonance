import re
import subprocess
import sys
import threading
from pathlib import Path

from conftest import wait_for


def login(c):
    c.post("/api/auth/login")
    url = wait_for(lambda: c.get("/api/auth").json()["login"]["url"])
    wait_for(lambda: c.get("/api/auth").json()["logged_in"])
    return url


def qobuz_login(c, email="listener@example.com"):
    token = "x" * 61
    r = c.post("/api/auth/qobuz/login", json={"email": email, "token": token})
    assert r.status_code == 200, r.text
    assert token not in r.text
    return token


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


def test_qobuz_login_logout(client):
    assert client.get("/api/auth", params={"provider": "qobuz"}).json()["logged_in"] is False
    token = qobuz_login(client)
    r = client.get("/api/auth", params={"provider": "qobuz"})
    assert r.json()["logged_in"] is True and r.json()["user_id"] == "listener@example.com"
    assert token not in r.text
    assert client.qobuz_config.stat().st_mode & 0o777 == 0o600
    assert client.post("/api/auth/qobuz/logout").json()["logged_in"] is False
    assert not client.qobuz_config.exists()


def test_qobuz_auth_requires_app_id_for_import(client):
    qobuz_login(client)
    config = client.qobuz_config.read_text()
    client.qobuz_config.write_text("\n".join(
        line for line in config.splitlines() if not line.startswith("app_id")
    ))
    assert client.get("/api/auth", params={"provider": "qobuz"}).json()["logged_in"] is False
    assert client.post("/api/playlists/import", json={
        "provider": "qobuz", "url": "https://www.deezer.com/playlist/1479458365",
    }).status_code == 401


def test_qobuz_login_rejects_bad_credentials(client):
    for body in (
        {"email": "bad", "token": "x" * 61},
        {"email": "listener@example.com", "token": "short"},
    ):
        assert client.post("/api/auth/qobuz/login", json=body).status_code == 400
    token = "y" * 61
    r = client.post("/api/auth/qobuz/login", json={"email": "fail@example.com", "token": token})
    assert r.status_code == 400 and token not in r.text and "configuration refused" not in r.text
    secret = "z" * 61
    r = client.post("/api/auth/qobuz/login", json={"email": "listener@example.com", "token": [secret]})
    assert r.status_code == 400 and secret not in r.text
    assert not client.qobuz_config.exists()


def test_provider_auth_is_independent(client):
    login(client)
    r = client.post("/api/downloads", json={
        "provider": "qobuz", "urls": ["album/abc123"], "quality": "27",
    })
    assert r.status_code == 401
    qobuz_login(client)
    assert client.get("/api/auth").json()["logged_in"] is True
    assert client.get("/api/auth", params={"provider": "qobuz"}).json()["logged_in"] is True
    client.post("/api/auth/logout")
    assert client.get("/api/auth", params={"provider": "qobuz"}).json()["logged_in"] is True


def test_qobuz_download_validation(client):
    qobuz_login(client)
    for bad in (
        "https://evil.com/album/1", "album/1; rm -rf /", "$(id)",
        "ftp://play.qobuz.com/album/1", "https://play.qobuz.com/album/id/extra",
    ):
        r = client.post("/api/downloads", json={"provider": "qobuz", "urls": [bad]})
        assert r.status_code == 400
    base = {"provider": "qobuz", "urls": ["album/abc123"]}
    assert client.post("/api/downloads", json={**base, "quality": "max"}).status_code == 400
    assert client.post("/api/downloads", json={**base, "path": "../.."}).status_code == 400
    assert client.post("/api/downloads", json={**base, "provider": "deezer"}).status_code == 422


def test_normalize_qobuz_resource():
    from app.main import normalize_qobuz_resource as n
    assert n("https://www.qobuz.com/us-en/album/rumours-fleetwood-mac/0603497941032") == "https://play.qobuz.com/album/0603497941032"
    assert n("https://open.qobuz.com/album/0603497941032") == "https://play.qobuz.com/album/0603497941032"
    assert n("https://play.qobuz.com/playlist/5388296") == "https://play.qobuz.com/playlist/5388296"
    assert n("album/abc123") == "https://play.qobuz.com/album/abc123"
    for bad in ("https://evil.com/album/1", "album/1; id", "$(id)", "ftp://play.qobuz.com/album/1"):
        try:
            n(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_qobuz_download_runs_with_expected_args(client):
    qobuz_login(client)
    jid = client.post("/api/downloads", json={
        "provider": "qobuz",
        "urls": [
            "https://www.qobuz.com/us-en/album/rumours-fleetwood-mac/0603497941032",
            "https://play.qobuz.com/playlist/5388296",
        ],
        "quality": "27", "path": "Jazz", "threads": 99,
    }).json()["id"]
    job = wait_for(lambda: (j := client.get(f"/api/downloads/{jid}").json())["status"] != "running" and j)
    assert job["status"] == "done" and job["provider"] == "qobuz"
    assert job["urls"] == [
        "https://play.qobuz.com/album/0603497941032",
        "https://play.qobuz.com/playlist/5388296",
    ]
    args = job["log"][0]
    assert "QOBUZ ARGS:" in args and "-q 27" in args and "--max-workers 4" in args
    assert f"-d {client.music}/Jazz" in args and (client.music / "Jazz").is_dir()
    assert "100%" in job["log"]
    assert "x" * 61 not in "\n".join(job["log"])
    assert any("token output: ***" in line for line in job["log"])


def test_playlist_import_requires_destination_login(client):
    response = client.post("/api/playlists/import", json={
        "provider": "tidal",
        "url": "https://www.deezer.com/playlist/1479458365",
    })
    assert response.status_code == 401
    assert client.get("/api/playlists/imports/missing").status_code == 404


def test_playlist_import_validates_url_and_name(client):
    login(client)
    valid_url = "https://www.deezer.com/playlist/1479458365"
    for url in (
        "https://evil.example/playlist/1479458365",
        "http://www.deezer.com/playlist/1479458365",
        "not-a-url",
        "https://www.deezer.com/playlist/1479458365" + "x" * 2048,
    ):
        response = client.post("/api/playlists/import", json={"provider": "tidal", "url": url})
        assert response.status_code == 400
    for name in ("x" * 101, "bad\nname", "bad\x00name"):
        response = client.post("/api/playlists/import", json={
            "provider": "tidal", "url": valid_url, "name": name,
        })
        assert response.status_code == 400
    assert client.post("/api/playlists/import", json={
        "provider": "deezer", "url": valid_url,
    }).status_code == 422


def test_playlist_import_job_running_then_done(client, monkeypatch):
    import app.main as main

    qobuz_login(client)
    started = threading.Event()
    release = threading.Event()
    captured = {}

    def fake_import(ref, provider, name, tidal_path, qobuz_path, progress, **kwargs):
        captured.update(ref=ref, provider=provider, name=name, tidal_path=tidal_path, qobuz_path=qobuz_path)
        started.set()
        assert release.wait(5)
        progress("Analyse terminée")
        return {
            "source": ref.kind,
            "source_name": "Mix public",
            "source_url": ref.url,
            "source_count": 1,
            "matched_count": 1,
            "unmatched_count": 0,
            "matched": [],
            "unmatched": [],
            "warnings": ["Avertissement public"],
            "added_count": 1,
            "destination": {
                "provider": provider,
                "id": "private-id",
                "url": "https://play.qobuz.com/playlist/private-id",
                "name": name,
            },
        }

    monkeypatch.setattr(main, "run_playlist_import", fake_import)
    response = client.post("/api/playlists/import", json={
        "provider": "qobuz",
        "url": "https://www.deezer.com/playlist/1479458365",
        "name": "Mon import",
    })
    assert response.status_code == 200, response.text
    jid = response.json()["id"]
    assert started.wait(2)
    assert client.get(f"/api/playlists/imports/{jid}").json()["status"] == "running"
    release.set()
    job = wait_for(lambda: (j := client.get(f"/api/playlists/imports/{jid}").json())["status"] != "running" and j)
    assert job["status"] == "done"
    assert job["provider"] == "qobuz"
    assert job["source"] == "deezer"
    assert job["url"] == "https://api.deezer.com/playlist/1479458365"
    assert job["result"]["destination"]["url"] == "https://play.qobuz.com/playlist/private-id"
    assert job["result"]["warnings"] == ["Avertissement public"]
    assert job["log"] == ["Analyse terminée"]
    assert captured["provider"] == "qobuz"
    assert captured["name"] == "Mon import"
    assert captured["tidal_path"] == main.AUTH_FILE
    assert captured["qobuz_path"] == main.QOBUZ_CONFIG_FILE
    assert client.get("/api/playlists/imports").json()[0]["id"] == jid
    assert "x" * 61 not in response.text + str(job)


def test_playlist_import_expected_failure_preserves_result(client, monkeypatch):
    import app.main as main
    from app.playlist_import import PlaylistImportError

    login(client)

    def fake_import(*args, **kwargs):
        raise PlaylistImportError("Aucune correspondance fiable", {
            "matched_count": 0,
            "unmatched_count": 2,
            "unmatched": [{"title": "Titre", "artist": "Artiste", "reason": "Aucune correspondance fiable"}],
        })

    monkeypatch.setattr(main, "run_playlist_import", fake_import)
    jid = client.post("/api/playlists/import", json={
        "provider": "tidal", "url": "https://www.deezer.com/playlist/1479458365",
    }).json()["id"]
    job = wait_for(lambda: (j := client.get(f"/api/playlists/imports/{jid}").json())["status"] != "running" and j)
    assert job["status"] == "failed"
    assert job["result"]["unmatched_count"] == 2
    assert job["last"] == "Aucune correspondance fiable"


def test_playlist_import_unexpected_error_does_not_leak_details(client, monkeypatch):
    import app.main as main

    login(client)
    secret = "sensitive-runtime-detail"

    def fake_import(*args, **kwargs):
        raise RuntimeError(secret)

    monkeypatch.setattr(main, "run_playlist_import", fake_import)
    jid = client.post("/api/playlists/import", json={
        "provider": "tidal", "url": "https://www.deezer.com/playlist/1479458365",
    }).json()["id"]
    job = wait_for(lambda: (j := client.get(f"/api/playlists/imports/{jid}").json())["status"] != "running" and j)
    assert job["status"] == "failed"
    assert job["last"] == "Erreur inattendue (RuntimeError)"
    assert secret not in str(job)


def test_playlist_import_waits_for_review_and_validates_candidate(client, monkeypatch):
    import app.main as main
    from app.playlist_destinations import DestinationTrack
    from app.playlist_sources import SourceTrack

    login(client)
    entered = threading.Event()
    calls = []

    def fake_import(ref, provider, name, tidal_path, qobuz_path, progress, review_handler=None):
        calls.append("search")
        entered.set()
        selected = review_handler(
            SourceTrack("Titre ambigu", "Artiste"),
            [
                DestinationTrack("candidate-1", "Titre ambigu", "Artiste", 180000),
                DestinationTrack("candidate-2", "Titre ambigu", "Artiste", 180000),
            ],
            "Correspondance ambiguë",
        )
        calls.append("create")
        return {
            "source": ref.kind,
            "source_name": "Mix public",
            "source_url": ref.url,
            "matched_count": int(selected is not None),
            "unmatched_count": int(selected is None),
            "matched": [],
            "unmatched": [],
            "warnings": [],
            "added_count": int(selected is not None),
        }

    monkeypatch.setattr(main, "run_playlist_import", fake_import)
    response = client.post("/api/playlists/import", json={
        "provider": "tidal", "url": "https://www.deezer.com/playlist/1479458365",
    })
    assert response.status_code == 200
    jid = response.json()["id"]
    assert entered.wait(2)
    job = wait_for(lambda: (j := client.get(f"/api/playlists/imports/{jid}").json()).get("status") == "review" and j)
    assert calls == ["search"]
    assert job["review"]["title"] == "Titre ambigu"
    assert [candidate["id"] for candidate in job["review"]["candidates"]] == ["candidate-1", "candidate-2"]
    assert "event" not in job
    review_id = job["review"]["id"]

    stale = client.post(f"/api/playlists/imports/{jid}/review", json={"review_id": "stale", "candidate_id": "candidate-1"})
    assert stale.status_code == 409
    invalid = client.post(f"/api/playlists/imports/{jid}/review", json={"review_id": review_id, "candidate_id": "not-proposed"})
    assert invalid.status_code == 400
    assert client.get(f"/api/playlists/imports/{jid}").json()["status"] == "review"

    accepted = client.post(f"/api/playlists/imports/{jid}/review", json={"review_id": review_id, "candidate_id": "candidate-2"})
    assert accepted.status_code == 200
    job = wait_for(lambda: (j := client.get(f"/api/playlists/imports/{jid}").json()).get("status") == "done" and j)
    assert calls == ["search", "create"]
    assert job["result"]["matched_count"] == 1
    assert job["review"] is None
    assert client.post(f"/api/playlists/imports/{jid}/review", json={"review_id": review_id, "candidate_id": None}).status_code == 409
