"""Resonance : petite interface web autour du CLI `tiddl` (on pilote le CLI, pas ses internes)."""
import asyncio
import json
import os
import re
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

MUSIC_ROOT = Path(os.environ.get("MUSIC_ROOT", "/music")).resolve()
TIDDL_PATH = Path(os.environ.get("TIDDL_PATH", "/config"))
AUTH_FILE = TIDDL_PATH / "auth.json"
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
LOGIN_URL = re.compile(r"https?://[^\s'\"]*tidal\.com[^\s'\"]*")
BOX = " │┃╭╮╰╯┏┓┗┛─━┌┐└┘├┤┬┴┼"  # bordures des panneaux d'erreur rich
RES_TYPES = ("track", "video", "album", "playlist", "artist", "mix")
DIGIT_TYPES = {"track", "video", "album", "artist"}
TIDAL_HOSTS = {"tidal.com", "www.tidal.com", "listen.tidal.com", "link.tidal.com"}
QUALITIES = {"low", "normal", "high", "max"}

app = FastAPI(title="Resonance")
login_state: dict = {"proc": None, "url": None, "status": "idle", "log": []}
jobs: dict[str, dict] = {}


def safe_path(rel: str) -> Path:
    """Résout un chemin relatif à MUSIC_ROOT et refuse toute sortie du dossier monté."""
    p = (MUSIC_ROOT / rel.lstrip("/")).resolve()
    if p != MUSIC_ROOT and MUSIC_ROOT not in p.parents:
        raise HTTPException(400, "Chemin hors du dossier de musique")
    return p


def clean(line: str) -> str:
    return ANSI.sub("", line).replace("\r", "").strip()


def clean_job_line(line: str) -> str:
    """Nettoie une ligne de sortie tiddl : ANSI, retours chariot et bordures de panneaux rich."""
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
def auth_status():
    return {**auth_info(), "login": {k: login_state[k] for k in ("url", "status", "log")}}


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
    quality: str = "max"
    path: str = ""
    threads: int = 2


async def run_job(job: dict, cmd: list[str]):
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "NO_COLOR": "1", "COLUMNS": "160"},
    )
    job["proc"] = proc
    assert proc.stdout
    async for raw in proc.stdout:
        # rich réécrit la barre de progression avec des \r : on garde le dernier segment
        for seg in raw.decode(errors="replace").split("\r"):
            line = clean_job_line(seg)
            if line:
                job["log"].append(line)
                print(f"[job {job['id']}] {line}", flush=True)  # visible dans `docker compose logs`
        job["log"] = job["log"][-400:]
    code = await proc.wait()
    job["status"] = "cancelled" if job["status"] == "cancelling" else ("done" if code == 0 else "failed")
    job["finished"] = time.time()


@app.post("/api/downloads")
async def start_download(req: DownloadReq):
    if not auth_info()["logged_in"]:
        raise HTTPException(401, "Non connecté à Tidal")
    raw_urls = [u.strip() for u in req.urls if u.strip()]
    if not raw_urls:
        raise HTTPException(400, "Aucune URL")
    urls = []
    for u in raw_urls:
        try:
            r = normalize_resource(u)
        except ValueError:
            raise HTTPException(400, f"URL Tidal non reconnue : {u[:120]}")
        if r not in urls:
            urls.append(r)
    if req.quality not in QUALITIES:
        raise HTTPException(400, "Qualité invalide")
    dest = safe_path(req.path)
    dest.mkdir(parents=True, exist_ok=True)
    threads = max(1, min(req.threads, 4))
    cmd = ["tiddl", "download", "-p", str(dest), "-q", req.quality, "-t", str(threads), "url", *urls]
    job = {"id": uuid.uuid4().hex[:8], "urls": urls, "quality": req.quality,
           "path": req.path or "/", "status": "running", "log": [], "started": time.time()}
    jobs[job["id"]] = job
    asyncio.create_task(run_job(job, cmd))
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


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
