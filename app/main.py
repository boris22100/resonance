"""Resonance : interface web autour des CLI `tiddl` et `qobuz-dl`."""
import asyncio
import configparser
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.playlist_import import PlaylistImportError, import_playlist as run_playlist_import
from app.playlist_sources import SourceError, SourceRef, parse_source_url

MUSIC_ROOT = Path(os.environ.get("MUSIC_ROOT", "/music")).resolve()
TIDDL_PATH = Path(os.environ.get("TIDDL_PATH", "/config"))
QOBUZ_PATH = Path(os.environ.get("QOBUZ_PATH", "/config"))
AUTH_FILE = TIDDL_PATH / "auth.json"
QOBUZ_CONFIG_FILE = QOBUZ_PATH / "qobuz-dl" / "config.ini"
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
LOGIN_URL = re.compile(r"https?://[^\s'\"]*tidal\.com[^\s'\"]*")
BOX = " │┃╭╮╰╯┏┓┗┛─━┌┐└┘├┤┬┴┼"  # bordures des panneaux d'erreur rich
RES_TYPES = ("track", "video", "album", "playlist", "artist", "mix")
DIGIT_TYPES = {"track", "video", "album", "artist"}
TIDAL_HOSTS = {"tidal.com", "www.tidal.com", "listen.tidal.com", "link.tidal.com"}
QOBUZ_HOSTS = {"qobuz.com", "www.qobuz.com", "open.qobuz.com", "play.qobuz.com"}
QOBUZ_RES_TYPES = ("track", "album", "artist", "playlist", "label")
QUALITIES = {
    "tidal": {"low", "normal", "high", "max"},
    "qobuz": {"5", "6", "7", "27"},
}
Provider = Literal["tidal", "qobuz"]

app = FastAPI(title="Resonance")
login_state: dict = {"proc": None, "url": None, "status": "idle", "log": []}
jobs: dict[str, dict] = {}
import_jobs: dict[str, dict] = {}
import_reviews: dict[str, dict] = {}
qobuz_login_running = False


def safe_path(rel: str) -> Path:
    """Résout un chemin relatif à MUSIC_ROOT et refuse toute sortie du dossier monté."""
    p = (MUSIC_ROOT / rel.lstrip("/")).resolve()
    if p != MUSIC_ROOT and MUSIC_ROOT not in p.parents:
        raise HTTPException(400, "Chemin hors du dossier de musique")
    return p


def clean(line: str) -> str:
    return ANSI.sub("", line).replace("\r", "").strip()


def clean_job_line(line: str) -> str:
    """Nettoie une ligne de sortie des CLI : ANSI, retours chariot et bordures rich."""
    return clean(line).strip(BOX)


def normalize_resource(raw: str) -> str:
    """Transforme un lien Tidal en `type/id` (ce que tiddl sait lire).

    Gère les URL avec « slug », ex. https://tidal.com/album/dandelion/513584742,
    que tiddl rejette (il prend « dandelion » pour l'identifiant).
    """
    raw = raw.strip()
    parsed = urlparse(raw)
    if parsed.scheme and (parsed.scheme not in ("http", "https") or parsed.hostname not in TIDAL_HOSTS):
        raise ValueError("hôte non reconnu")
    segs = [x for x in parsed.path.split("/") if x]
    for i, seg in enumerate(segs):
        if seg not in RES_TYPES:
            continue
        rest = segs[i + 1:]
        if seg in DIGIT_TYPES:
            rid = next((x for x in rest if x.isdigit()), None)
        else:
            rid = rest[0] if rest and re.fullmatch(r"[\w-]+", rest[0]) else None
        if rid:
            return f"{seg}/{rid}"
    raise ValueError("type ou identifiant introuvable")


def normalize_qobuz_resource(raw: str) -> str:
    raw = raw.strip()
    parsed = urlparse(raw)
    if parsed.params:
        raise ValueError("paramètres de chemin non reconnus")
    segs = [x for x in parsed.path.split("/") if x]
    if not parsed.scheme and not parsed.netloc:
        if (len(segs) == 2 and segs[0] in QOBUZ_RES_TYPES
                and re.fullmatch(r"[A-Za-z0-9_-]+", segs[1])):
            return f"https://play.qobuz.com/{segs[0]}/{segs[1]}"
        raise ValueError("type ou identifiant introuvable")
    if (parsed.scheme not in ("http", "https") or parsed.hostname not in QOBUZ_HOSTS):
        raise ValueError("hôte non reconnu")
    for i, seg in enumerate(segs):
        if seg not in QOBUZ_RES_TYPES:
            continue
        rest = segs[i + 1:]
        allowed_lengths = (1, 2) if parsed.hostname in ("qobuz.com", "www.qobuz.com") else (1,)
        if len(rest) not in allowed_lengths:
            continue
        rid = rest[-1]
        if re.fullmatch(r"[A-Za-z0-9_-]+", rid):
            return f"https://play.qobuz.com/{seg}/{rid}"
    raise ValueError("type ou identifiant introuvable")


# ---------- Auth ----------
def auth_info() -> dict:
    try:
        d = json.loads(AUTH_FILE.read_text())
    except (FileNotFoundError, ValueError):
        return {"logged_in": False}
    if not d.get("token"):
        return {"logged_in": False}
    return {
        "logged_in": True,
        "user_id": d.get("user_id"),
        "country": d.get("country_code"),
        "expires_at": d.get("expires_at"),
        "expired": bool(d.get("expires_at") and d["expires_at"] < time.time()),
    }


def qobuz_settings(path: Path = QOBUZ_CONFIG_FILE) -> tuple[str, str, str]:
    config = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding="utf-8") as f:
            config.read_file(f)
        section = "qobuz" if config.has_section("qobuz") else "DEFAULT"
        return (
            config.get(section, "email", fallback=""),
            config.get(section, "auth_token", fallback=""),
            config.get(section, "app_id", fallback=""),
        )
    except (OSError, configparser.Error):
        return "", "", ""


def qobuz_credentials(path: Path = QOBUZ_CONFIG_FILE) -> tuple[str, str]:
    email, token, _ = qobuz_settings(path)
    return email, token


def qobuz_auth_info() -> dict:
    email, token, app_id = qobuz_settings()
    if not token or not app_id:
        return {"logged_in": False}
    return {
        "logged_in": True,
        "user_id": email,
        "country": "",
        "expires_at": None,
        "expired": False,
    }


def provider_auth_info(provider: Provider) -> dict:
    return qobuz_auth_info() if provider == "qobuz" else auth_info()


async def run_login(proc: asyncio.subprocess.Process):
    assert proc.stdout
    async for raw in proc.stdout:
        line = clean(raw.decode(errors="replace"))
        if not line:
            continue
        login_state["log"].append(line)
        m = LOGIN_URL.search(line)
        if m and not login_state["url"]:
            login_state["url"] = m.group(0)
            login_state["status"] = "waiting"
    code = await proc.wait()
    login_state["status"] = "done" if auth_info()["logged_in"] and code == 0 else "failed"


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/auth")
def auth_status(provider: Provider = "tidal"):
    if provider == "qobuz":
        return {
            **qobuz_auth_info(),
            "provider": provider,
            "login": {"url": None, "status": "idle", "log": []},
        }
    return {
        **auth_info(),
        "provider": provider,
        "login": {k: login_state[k] for k in ("url", "status", "log")},
    }


@app.post("/api/auth/login")
async def auth_login():
    p = login_state["proc"]
    if p and p.returncode is None:
        return {"url": login_state["url"], "status": login_state["status"]}
    login_state.update(url=None, status="starting", log=[])
    proc = await asyncio.create_subprocess_exec(
        "tiddl", "auth", "login", "--no-browser",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "NO_COLOR": "1", "COLUMNS": "200"},
    )
    login_state["proc"] = proc
    asyncio.create_task(run_login(proc))
    return {"status": "starting"}


@app.post("/api/auth/logout")
async def auth_logout():
    p = login_state["proc"]
    if p and p.returncode is None:
        p.terminate()
    proc = await asyncio.create_subprocess_exec(
        "tiddl", "auth", "logout", "--force",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    await proc.communicate()
    login_state.update(url=None, status="idle", log=[])
    return auth_info()


@app.post("/api/auth/qobuz/login")
async def qobuz_login(request: Request):
    global qobuz_login_running
    try:
        body = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(400, "Requête Qobuz invalide")
    if not isinstance(body, dict):
        raise HTTPException(400, "Requête Qobuz invalide")
    email, token = body.get("email"), body.get("token")
    if not isinstance(email, str) or not isinstance(token, str):
        raise HTTPException(400, "Identifiants Qobuz invalides")
    email, token = email.strip(), token.strip()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(400, "Adresse e-mail Qobuz invalide")
    if not 60 < len(token) <= 4096 or any(c.isspace() for c in token):
        raise HTTPException(400, "Jeton Qobuz invalide")
    if qobuz_login_running:
        raise HTTPException(409, "Configuration Qobuz déjà en cours")
    qobuz_login_running = True
    temp_dir = None
    proc = None
    try:
        QOBUZ_PATH.mkdir(parents=True, exist_ok=True)
        temp_dir = Path(tempfile.mkdtemp(prefix=".qobuz-login-", dir=QOBUZ_PATH))
        proc = await asyncio.create_subprocess_exec(
            "qobuz-dl", "-r",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env={**os.environ, "CONFIG_DIR": str(temp_dir), "NO_COLOR": "1"},
        )
        answers = "\n".join((email, token, "yes", "no", str(MUSIC_ROOT), "", "27")) + "\n"
        try:
            await asyncio.wait_for(proc.communicate(answers.encode()), timeout=60)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise HTTPException(504, "Délai dépassé pendant la configuration Qobuz")
        generated = temp_dir / "qobuz-dl" / "config.ini"
        if proc.returncode != 0 or not generated.is_file():
            raise HTTPException(400, "Configuration Qobuz impossible ; vérifiez le client et réessayez")
        if qobuz_credentials(generated) != (email, token):
            raise HTTPException(400, "Configuration Qobuz invalide")
        QOBUZ_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        os.replace(generated, QOBUZ_CONFIG_FILE)
        QOBUZ_CONFIG_FILE.chmod(0o600)
        return qobuz_auth_info()
    except HTTPException:
        raise
    except OSError:
        raise HTTPException(500, "Client Qobuz indisponible")
    finally:
        if proc is not None and proc.returncode is None:
            try:
                proc.kill()
                await proc.wait()
            except OSError:
                pass
        qobuz_login_running = False
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)


@app.post("/api/auth/qobuz/logout")
def qobuz_logout():
    if qobuz_login_running:
        raise HTTPException(409, "Configuration Qobuz déjà en cours")
    try:
        QOBUZ_CONFIG_FILE.unlink()
    except FileNotFoundError:
        pass
    return qobuz_auth_info()


# ---------- Explorateur de dossiers (borné à /music) ----------
class Mkdir(BaseModel):
    path: str
    name: str


@app.get("/api/fs")
def fs_list(path: str = ""):
    p = safe_path(path)
    if not p.is_dir():
        raise HTTPException(404, "Dossier introuvable")
    dirs = sorted(d.name for d in p.iterdir() if d.is_dir() and not d.name.startswith("."))
    def rel(x: Path) -> str:
        return "" if x == MUSIC_ROOT else str(x.relative_to(MUSIC_ROOT))

    return {"path": rel(p), "parent": None if p == MUSIC_ROOT else rel(p.parent), "dirs": dirs}


@app.post("/api/fs/mkdir")
def fs_mkdir(body: Mkdir):
    if not re.fullmatch(r"[^/\\\0]{1,100}", body.name) or body.name in (".", ".."):
        raise HTTPException(400, "Nom de dossier invalide")
    (safe_path(body.path) / body.name).mkdir(parents=True, exist_ok=True)
    return {"ok": True}


# ---------- Téléchargements ----------
class DownloadReq(BaseModel):
    urls: list[str]
    provider: Provider = "tidal"
    quality: str | None = None
    path: str = ""
    threads: int = 2


class PlaylistImportReq(BaseModel):
    url: str
    provider: Provider
    name: str | None = None


class PlaylistReviewReq(BaseModel):
    review_id: str
    candidate_id: str | None = None


async def run_job(job: dict, cmd: list[str], extra_env: dict | None = None):
    secret = qobuz_credentials()[1] if job.get("provider") == "qobuz" else ""
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, **(extra_env or {}), "NO_COLOR": "1", "COLUMNS": "160"},
    )
    job["proc"] = proc
    assert proc.stdout
    async for raw in proc.stdout:
        # rich réécrit la barre de progression avec des \r : on garde le dernier segment
        for seg in raw.decode(errors="replace").split("\r"):
            line = clean_job_line(seg)
            if secret:
                line = line.replace(secret, "***")
            if line:
                job["log"].append(line)
                print(f"[job {job['id']}] {line}", flush=True)  # visible dans `docker compose logs`
        job["log"] = job["log"][-400:]
    code = await proc.wait()
    job["status"] = "cancelled" if job["status"] == "cancelling" else ("done" if code == 0 else "failed")
    job["finished"] = time.time()


async def run_import_job(job: dict, ref: SourceRef, requested_name: str | None):
    def progress(message: str):
        line = clean(message)
        if not line:
            return
        job["log"].append(line)
        job["log"] = job["log"][-400:]
        print(f"[import {job['id']}] {line}", flush=True)

    def review_handler(track, candidates, reason):
        state = {"id": uuid.uuid4().hex[:8], "event": threading.Event(), "candidates": candidates, "decision": None}
        import_reviews[job["id"]] = state
        job["review"] = {
            "id": state["id"],
            "title": track.title,
            "artist": track.artist,
            "reason": reason,
            "candidates": [
                {
                    "id": candidate.id,
                    "title": candidate.title,
                    "artist": candidate.artist,
                    "duration_ms": candidate.duration_ms,
                    "isrc": candidate.isrc,
                }
                for candidate in candidates
            ],
        }
        job["status"] = "review"
        progress(f"Validation requise : {track.title}")
        try:
            state["event"].wait()
            return state["decision"]
        finally:
            import_reviews.pop(job["id"], None)
            job["review"] = None
            if job["status"] == "review":
                job["status"] = "running"

    try:
        result = await asyncio.to_thread(
            run_playlist_import,
            ref,
            job["provider"],
            requested_name,
            AUTH_FILE,
            QOBUZ_CONFIG_FILE,
            progress,
            review_handler=review_handler,
        )
        job["result"] = result
        job["status"] = "done"
    except PlaylistImportError as exc:
        job["result"] = exc.result
        job["status"] = "failed"
        progress(str(exc))
    except Exception as exc:
        job["status"] = "failed"
        progress(f"Erreur inattendue ({type(exc).__name__})")
    finally:
        job["finished"] = time.time()


@app.post("/api/downloads")
async def start_download(req: DownloadReq):
    provider = req.provider
    service = "Qobuz" if provider == "qobuz" else "Tidal"
    if not provider_auth_info(provider)["logged_in"]:
        raise HTTPException(401, f"Non connecté à {service}")
    raw_urls = [u.strip() for u in req.urls if u.strip()]
    if not raw_urls:
        raise HTTPException(400, "Aucune URL")
    normalize = normalize_qobuz_resource if provider == "qobuz" else normalize_resource
    urls = []
    for u in raw_urls:
        try:
            r = normalize(u)
        except ValueError:
            raise HTTPException(400, f"URL {service} non reconnue : {u[:120]}")
        if r not in urls:
            urls.append(r)
    quality = req.quality or ("27" if provider == "qobuz" else "max")
    if quality not in QUALITIES[provider]:
        raise HTTPException(400, "Qualité invalide")
    dest = safe_path(req.path)
    dest.mkdir(parents=True, exist_ok=True)
    threads = max(1, min(req.threads, 4))
    if provider == "qobuz":
        cmd = ["qobuz-dl", "dl", "-d", str(dest), "-q", quality,
               "--max-workers", str(threads), *urls]
        extra_env = {"CONFIG_DIR": str(QOBUZ_PATH)}
    else:
        cmd = ["tiddl", "download", "-p", str(dest), "-q", quality,
               "-t", str(threads), "url", *urls]
        extra_env = None
    job = {"id": uuid.uuid4().hex[:8], "provider": provider, "urls": urls, "quality": quality,
           "path": req.path or "/", "status": "running", "log": [], "started": time.time()}
    jobs[job["id"]] = job
    asyncio.create_task(run_job(job, cmd, extra_env))
    return {"id": job["id"]}


def public(job: dict, full=False) -> dict:
    d = {k: v for k, v in job.items() if k not in ("proc", "log")}
    d["last"] = job["log"][-1] if job["log"] else ""
    d["log"] = job["log"][-(150 if full else 40):]
    return d


@app.get("/api/downloads")
def list_jobs():
    return [public(j) for j in sorted(jobs.values(), key=lambda j: -j["started"])]


@app.get("/api/downloads/{jid}")
def get_job(jid: str):
    if jid not in jobs:
        raise HTTPException(404)
    return public(jobs[jid], full=True)


@app.post("/api/downloads/{jid}/cancel")
def cancel_job(jid: str):
    j = jobs.get(jid)
    if not j:
        raise HTTPException(404)
    if j["status"] == "running" and j.get("proc"):
        j["status"] = "cancelling"
        j["proc"].terminate()
    return public(j)


@app.post("/api/playlists/import")
async def start_playlist_import(req: PlaylistImportReq):
    service = "Qobuz" if req.provider == "qobuz" else "Tidal"
    if not provider_auth_info(req.provider)["logged_in"]:
        raise HTTPException(401, f"Non connecté à {service}")
    if len(req.url) > 2048:
        raise HTTPException(400, "URL trop longue")
    if req.name and (len(req.name) > 100 or re.search(r"[\x00-\x1f\x7f]", req.name)):
        raise HTTPException(400, "Nom de playlist invalide")
    try:
        ref = parse_source_url(req.url)
    except SourceError as exc:
        raise HTTPException(400, str(exc)) from None
    job = {
        "id": uuid.uuid4().hex[:8],
        "provider": req.provider,
        "source": ref.kind,
        "url": ref.url,
        "name": req.name or "",
        "status": "running",
        "review": None,
        "log": [],
        "started": time.time(),
    }
    import_jobs[job["id"]] = job
    asyncio.create_task(run_import_job(job, ref, req.name))
    return {"id": job["id"]}


@app.get("/api/playlists/imports")
def list_playlist_imports():
    return [public(job) for job in sorted(import_jobs.values(), key=lambda job: -job["started"])]


@app.get("/api/playlists/imports/{jid}")
def get_playlist_import(jid: str):
    if jid not in import_jobs:
        raise HTTPException(404)
    return public(import_jobs[jid], full=True)


@app.post("/api/playlists/imports/{jid}/review")
async def review_playlist_import(jid: str, req: PlaylistReviewReq):
    job = import_jobs.get(jid)
    if job is None:
        raise HTTPException(404, "Import introuvable")
    state = import_reviews.get(jid)
    if job.get("status") != "review" or state is None:
        raise HTTPException(409, "Cet import n’attend pas de validation")
    if req.review_id != state["id"]:
        raise HTTPException(409, "Cette validation a expiré")
    candidate = None
    if req.candidate_id is not None:
        candidate = next(
            (item for item in state["candidates"] if item.id == req.candidate_id),
            None,
        )
        if candidate is None:
            raise HTTPException(400, "Candidat de correspondance invalide")
    state["decision"] = candidate
    job["status"] = "running"
    job["review"] = None
    state["event"].set()
    return public(job)


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
