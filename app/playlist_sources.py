import json
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

MAX_TRACKS = 500
MAX_RESPONSE_BYTES = 15_000_000
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}
SOURCE_NAMES = {
    "spotify": "Spotify",
    "apple": "Apple Music",
    "deezer": "Deezer",
    "youtube": "YouTube Music",
}


class SourceError(ValueError):
    pass


@dataclass(frozen=True)
class SourceTrack:
    title: str
    artist: str
    duration_ms: int | None = None
    isrc: str | None = None
    source_id: str | None = None


@dataclass
class SourcePlaylist:
    name: str
    source: str
    url: str
    tracks: list[SourceTrack]
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SourceRef:
    kind: str
    id: str
    url: str


def parse_source_url(raw: str) -> SourceRef:
    raw = raw.strip()
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").casefold()
    except ValueError:
        raise SourceError("URL de playlist invalide") from None
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        raise SourceError("Une URL HTTPS publique est requise")
    parts = [part for part in parsed.path.split("/") if part]
    if host == "open.spotify.com" and "playlist" in parts:
        index = parts.index("playlist")
        if len(parts) == index + 2 and re.fullmatch(r"[A-Za-z0-9]{10,30}", parts[index + 1]):
            playlist_id = parts[index + 1]
            return SourceRef("spotify", playlist_id, f"https://open.spotify.com/embed/playlist/{playlist_id}")
    if host == "music.apple.com" and "playlist" in parts and "library" not in parts:
        index = parts.index("playlist")
        if len(parts) in (index + 2, index + 3) and re.fullmatch(r"pl\.[A-Za-z0-9._-]+", parts[-1]):
            playlist_id = parts[-1]
            path = "/".join(parts)
            return SourceRef("apple", playlist_id, f"https://music.apple.com/{path}")
    if host in ("deezer.com", "www.deezer.com") and "playlist" in parts:
        index = parts.index("playlist")
        if len(parts) == index + 2 and parts[index + 1].isdigit():
            playlist_id = parts[index + 1]
            return SourceRef("deezer", playlist_id, f"https://api.deezer.com/playlist/{playlist_id}")
    if host in ("music.youtube.com", "youtube.com", "www.youtube.com", "m.youtube.com"):
        playlist_id = parse_qs(parsed.query).get("list", [""])[0]
        if re.fullmatch(r"[A-Za-z0-9_-]{10,150}", playlist_id) and not playlist_id.startswith("RD"):
            query = urlencode({"list": playlist_id, "hl": "en", "gl": "US"})
            return SourceRef("youtube", playlist_id, f"https://music.youtube.com/playlist?{query}")
    raise SourceError("Plateforme non prise en charge : utilisez une playlist publique Spotify, Apple Music, Deezer ou YouTube Music")


def _loads(value: str, service: str):
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        raise SourceError(f"Réponse {service} illisible") from None


def _script_json(html: str, element_id: str, service: str):
    soup = BeautifulSoup(html, "html.parser")
    tag = soup.find("script", id=element_id)
    if tag is None:
        raise SourceError(f"Données {service} introuvables : playlist privée ou page incompatible")
    return _loads(tag.string or tag.get_text(), service)


def _find_key(obj, key: str):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for value in obj.values():
            found = _find_key(value, key)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = _find_key(value, key)
            if found is not None:
                return found
    return None


def _duration_ms(value) -> int | None:
    try:
        duration = int(value)
    except (TypeError, ValueError):
        return None
    return duration if duration > 0 else None


def _parse_spotify(html: str, ref: SourceRef) -> SourcePlaylist:
    data = _script_json(html, "__NEXT_DATA__", "Spotify")
    try:
        entity = data["props"]["pageProps"]["state"]["data"]["entity"]
        raw_tracks = entity["trackList"]
    except (KeyError, TypeError):
        raise SourceError("Playlist Spotify introuvable ou privée") from None
    if entity.get("type") != "playlist":
        raise SourceError("L’URL Spotify ne désigne pas une playlist")
    tracks = []
    for item in raw_tracks:
        if item.get("entityType") != "track" or item.get("isPlayable") is False:
            continue
        title = (item.get("title") or "").strip()
        if not title:
            continue
        tracks.append(SourceTrack(
            title=title,
            artist=(item.get("subtitle") or "").strip(),
            duration_ms=_duration_ms(item.get("duration")),
            source_id=item.get("uri"),
        ))
    warnings = []
    if len(tracks) >= 50:
        warnings.append("La page publique Spotify limite la lecture aux 50 premiers titres : l’import peut être incomplet.")
    return SourcePlaylist(
        name=(entity.get("name") or entity.get("title") or "Playlist Spotify").strip(),
        source="spotify",
        url=ref.url,
        tracks=tracks,
        warnings=warnings,
    )


def _apple_page(payload) -> tuple[list[dict], str, str | None]:
    first = payload
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        if not payload["data"]:
            raise SourceError("Données Apple Music incompatibles")
        first = payload["data"][0]
    elif isinstance(payload, list):
        if not payload:
            raise SourceError("Données Apple Music incompatibles")
        first = payload[0]
    page = first.get("data", first) if isinstance(first, dict) else {}
    sections = page.get("sections") if isinstance(page, dict) else None
    if not isinstance(sections, list):
        raise SourceError("Données Apple Music incompatibles")
    name = ""
    tracks = []
    for section in sections:
        items = section.get("items") or []
        if section.get("itemKind") == "containerDetailHeaderLockup" and items:
            name = (items[0].get("title") or "").strip()
        is_tracks = section.get("itemKind") == "trackLockup" or str(section.get("id", "")).startswith("track-list")
        if not is_tracks:
            continue
        for entry in items:
            descriptor = entry.get("contentDescriptor") or {}
            kind = descriptor.get("kind")
            if entry.get("hidden") is True or entry.get("isDisabled") is True or entry.get("isPlayable") is False:
                continue
            if kind and kind != "song":
                continue
            title = (entry.get("title") or "").strip()
            if not title:
                continue
            artists = [str(link.get("title") or "").strip() for link in entry.get("subtitleLinks") or []]
            artists = [artist for artist in artists if artist]
            artist = ", ".join(artists) or (entry.get("artistName") or "").strip()
            identifiers = descriptor.get("identifiers") or {}
            source_id = identifiers.get("storeAdamID")
            tracks.append(SourceTrack(
                title=title,
                artist=artist,
                duration_ms=_duration_ms(entry.get("duration")),
                source_id=str(source_id) if source_id else None,
            ))
    if not name:
        try:
            name = page["seoData"]["schemaContent"]["name"].strip()
        except (KeyError, TypeError, AttributeError):
            name = "Playlist Apple Music"
    return tracks, name, _apple_next_link(page)


def _apple_next_link(obj) -> str | None:
    keys = ("next", "nextPage", "nextPageUrl", "nextUrl", "loadMoreUrl", "moreUrl")
    if isinstance(obj, dict):
        for key in keys:
            value = obj.get(key)
            if isinstance(value, str) and value.startswith(("https://", "/")):
                return urljoin("https://music.apple.com", value)
        for value in obj.values():
            found = _apple_next_link(value)
            if found:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = _apple_next_link(value)
            if found:
                return found
    return None


def _parse_apple(html: str) -> tuple[list[SourceTrack], str, str | None]:
    payload = _script_json(html, "serialized-server-data", "Apple Music")
    return _apple_page(payload)


def _deezer_track(item: dict) -> SourceTrack | None:
    title = (item.get("title_short") or item.get("title") or "").strip()
    version = (item.get("title_version") or "").strip()
    if version and version.casefold() not in title.casefold():
        title = f"{title} ({version})".strip()
    if not title:
        return None
    artist = ((item.get("artist") or {}).get("name") or "").strip()
    duration = _duration_ms(item.get("duration"))
    return SourceTrack(
        title=title,
        artist=artist,
        duration_ms=duration * 1000 if duration else None,
        isrc=(item.get("isrc") or None),
        source_id=str(item.get("id")) if item.get("id") else None,
    )


def _decode_js_string(raw: str) -> str:
    def replace(match: re.Match) -> str:
        escape = match.group(1)
        if escape.startswith("x"):
            return chr(int(escape[1:], 16))
        if escape.startswith("u"):
            return chr(int(escape[1:], 16))
        return {
            "n": "\n", "r": "\r", "t": "\t", "\\": "\\",
            "'": "'", '"': '"', "/": "/",
        }.get(escape, escape)
    return re.sub(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)", replace, raw, flags=re.S)


def _youtube_initial_data(html: str):
    match = re.search(
        r"initialData\.push\(\{path:\s*'[^']*browse',\s*params:\s*JSON\.parse\('(.*?)'\),\s*data:\s*'(.*?)'\}\);",
        html,
        re.S,
    )
    if match:
        return _loads(_decode_js_string(match.group(2)), "YouTube Music")
    data = _script_json(html, "yt-initial-data", "YouTube Music") if re.search(r"id=[\"']yt-initial-data[\"']", html) else None
    if data is not None:
        return data
    marker = re.search(r"(?:var\s+)?ytInitialData\s*=\s*", html)
    if marker:
        try:
            return json.JSONDecoder().raw_decode(html[marker.end():].lstrip())[0]
        except ValueError:
            pass
    raise SourceError("Données YouTube Music introuvables : playlist privée ou page incompatible")


def _youtube_text(column: dict, fixed=False) -> str:
    key = "musicResponsiveListItemFixedColumnRenderer" if fixed else "musicResponsiveListItemFlexColumnRenderer"
    try:
        text = column[key]["text"]
    except (KeyError, TypeError):
        return ""
    if "simpleText" in text:
        return text["simpleText"].strip()
    return "".join(run.get("text", "") for run in text.get("runs", [])).strip()


def _youtube_duration(value: str) -> int | None:
    if not re.fullmatch(r"\d+(?::\d{2}){1,2}", value):
        return None
    parts = [int(part) for part in value.split(":")]
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + part
    return seconds * 1000


def _youtube_track(item: dict) -> SourceTrack | None:
    renderer = item.get("musicResponsiveListItemRenderer")
    if not renderer:
        return None
    columns = renderer.get("flexColumns") or []
    if not columns:
        return None
    title = _youtube_text(columns[0])
    if not title or title.casefold() in ("[private video]", "[deleted video]"):
        return None
    artist = _youtube_text(columns[1]) if len(columns) > 1 else ""
    artist = artist.split(" • ")[0].strip()
    fixed = renderer.get("fixedColumns") or []
    duration = _youtube_duration(_youtube_text(fixed[0], fixed=True)) if fixed else None
    playlist_data = renderer.get("playlistItemData") or {}
    video_id = playlist_data.get("videoId")
    if not video_id:
        endpoint = _find_key(renderer, "watchEndpoint") or {}
        video_id = endpoint.get("videoId")
    return SourceTrack(title=title, artist=artist, duration_ms=duration, source_id=video_id)


def _youtube_tracks(contents: list) -> list[SourceTrack]:
    tracks = []
    for item in contents:
        track = _youtube_track(item)
        if track:
            tracks.append(track)
    return tracks


def _youtube_token(contents: list) -> str | None:
    for item in reversed(contents):
        endpoint = (item.get("continuationItemRenderer") or {}).get("continuationEndpoint") or {}
        command = endpoint.get("continuationCommand") or {}
        if command.get("token"):
            return command["token"]
    return None


def _youtube_continuation_items(data: dict, playlist_id: str) -> list:
    items = []
    for action in data.get("onResponseReceivedActions") or []:
        for key in ("appendContinuationItemsAction", "reloadContinuationItemsCommand"):
            payload = action.get(key) or {}
            if payload.get("targetId") == playlist_id:
                items.extend(payload.get("continuationItems") or [])
    if items:
        return items
    shelf = _find_key(data, "musicPlaylistShelfContinuation") or _find_key(data, "musicPlaylistShelfRenderer")
    return (shelf or {}).get("contents") or []


def _youtube_config(html: str) -> tuple[str, str, str]:
    def value(key: str, required=True) -> str:
        match = re.search(rf'"{key}":"((?:\\.|[^"\\])*)"', html)
        if not match:
            if required:
                raise SourceError("Configuration YouTube Music incomplète")
            return ""
        return _loads(f'"{match.group(1)}"', "YouTube Music")
    return (
        value("INNERTUBE_API_KEY"),
        value("INNERTUBE_CLIENT_VERSION"),
        value("visitorData", required=False),
    )


class SourceFetcher:
    def __init__(self, session: requests.Session | None = None):
        self.session = session or requests.Session()

    def _request(self, method: str, url: str, service: str, hosts: set[str], **kwargs):
        headers = {**BROWSER_HEADERS, **kwargs.pop("headers", {})}
        kwargs.setdefault("timeout", 30)
        kwargs["allow_redirects"] = False
        kwargs["stream"] = True
        current_url = url
        for redirect_count in range(6):
            self._validate_url(current_url, service, hosts)
            try:
                response = self.session.request(method, current_url, headers=headers, **kwargs)
            except requests.RequestException:
                raise SourceError(f"{service} inaccessible") from None
            if method == "GET" and response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")
                response.close()
                if not location:
                    raise SourceError(f"Redirection {service} invalide")
                current_url = urljoin(current_url, location)
                continue
            if response.status_code != 200:
                response.close()
                raise SourceError(f"{service} : HTTP {response.status_code}")
            self._validate_url(response.url or current_url, service, hosts)
            self._read_response(response, service)
            return response
        raise SourceError(f"Trop de redirections {service}")

    @staticmethod
    def _validate_url(url: str, service: str, hosts: set[str]):
        try:
            parsed = urlparse(url)
            port = parsed.port
        except ValueError:
            raise SourceError(f"URL {service} invalide") from None
        if (
            parsed.scheme != "https"
            or (parsed.hostname or "").casefold() not in hosts
            or parsed.username
            or parsed.password
            or port not in (None, 443)
        ):
            raise SourceError(f"URL ou redirection {service} non autorisée")

    @staticmethod
    def _read_response(response, service: str):
        try:
            length = int(response.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length > MAX_RESPONSE_BYTES:
            response.close()
            raise SourceError(f"Réponse {service} trop volumineuse")
        content = bytearray()
        try:
            for chunk in response.iter_content(64 * 1024):
                content.extend(chunk)
                if len(content) > MAX_RESPONSE_BYTES:
                    raise SourceError(f"Réponse {service} trop volumineuse")
        except requests.RequestException:
            raise SourceError(f"Réponse {service} illisible") from None
        finally:
            response.close()
        response._content = bytes(content)
        response._content_consumed = True

    def _get(self, url: str, service: str, hosts: set[str]):
        return self._request("GET", url, service, hosts)

    def _text(self, response, service: str) -> str:
        return response.content.decode("utf-8", errors="replace")

    def _json(self, response, service: str):
        try:
            return response.json()
        except ValueError:
            raise SourceError(f"Réponse {service} illisible") from None

    def fetch(self, ref: SourceRef) -> SourcePlaylist:
        if ref.kind == "spotify":
            response = self._get(ref.url, "Spotify", {"open.spotify.com"})
            return _parse_spotify(self._text(response, "Spotify"), ref)
        if ref.kind == "apple":
            return self._fetch_apple(ref)
        if ref.kind == "deezer":
            return self._fetch_deezer(ref)
        if ref.kind == "youtube":
            return self._fetch_youtube(ref)
        raise SourceError("Source de playlist non prise en charge")

    def _fetch_apple(self, ref: SourceRef) -> SourcePlaylist:
        tracks = []
        warnings = []
        name = "Playlist Apple Music"
        url = ref.url
        has_more = False
        for _ in range(10):
            response = self._get(url, "Apple Music", {"music.apple.com"})
            page_tracks, name, next_url = _parse_apple(self._text(response, "Apple Music"))
            tracks.extend(page_tracks)
            has_more = bool(next_url)
            if not next_url or len(tracks) >= MAX_TRACKS:
                break
            url = next_url
        if has_more and len(tracks) < MAX_TRACKS:
            raise SourceError("Pagination Apple Music incomplète : import annulé")
        if has_more and len(tracks) >= MAX_TRACKS:
            warnings.append("Import limité aux 500 premiers titres Apple Music.")
        if not tracks:
            raise SourceError("La playlist Apple Music est vide ou indisponible")
        return SourcePlaylist(name, "apple", ref.url, tracks[:MAX_TRACKS], warnings)

    def _fetch_deezer(self, ref: SourceRef) -> SourcePlaylist:
        tracks = []
        warnings = []
        name = "Playlist Deezer"
        url = ref.url
        has_more = False
        for _ in range(10):
            payload = self._json(self._get(url, "Deezer", {"api.deezer.com"}), "Deezer")
            if payload.get("error") and not payload.get("tracks"):
                raise SourceError("Playlist Deezer introuvable ou privée")
            if "tracks" in payload:
                name = (payload.get("title") or name).strip()
                page = payload["tracks"]
                items = page.get("data") or []
                next_url = page.get("next")
            else:
                items = payload.get("data") or []
                next_url = payload.get("next")
            tracks.extend(track for item in items if (track := _deezer_track(item)) is not None)
            has_more = bool(next_url)
            if not next_url or len(tracks) >= MAX_TRACKS:
                break
            url = next_url
        if has_more and len(tracks) < MAX_TRACKS:
            raise SourceError("Pagination Deezer incomplète : import annulé")
        if has_more and len(tracks) >= MAX_TRACKS:
            warnings.append("Import limité aux 500 premiers titres Deezer.")
        if not tracks:
            raise SourceError("La playlist Deezer est vide ou indisponible")
        return SourcePlaylist(name, "deezer", ref.url, tracks[:MAX_TRACKS], warnings)

    def _fetch_youtube(self, ref: SourceRef) -> SourcePlaylist:
        response = self._request(
            "GET",
            ref.url,
            "YouTube Music",
            {"music.youtube.com"},
            headers={"Cookie": "SOCS=CAI"},
        )
        html = self._text(response, "YouTube Music")
        data = _youtube_initial_data(html)
        api_key, client_version, visitor_data = _youtube_config(html)
        shelf = _find_key(data, "musicPlaylistShelfRenderer") or {}
        contents = shelf.get("contents") or []
        microformat = _find_key(data, "microformatDataRenderer") or {}
        soup = BeautifulSoup(html, "html.parser")
        name = (microformat.get("title") or (soup.title.string if soup.title else "") or "Playlist YouTube Music").strip()
        tracks = []
        warnings = []
        for _ in range(6):
            tracks.extend(_youtube_tracks(contents))
            token = _youtube_token(contents)
            if not token or len(tracks) >= MAX_TRACKS:
                if token and len(tracks) >= MAX_TRACKS:
                    warnings.append("Import limité aux 500 premiers titres YouTube Music.")
                break
            client = {
                "clientName": "WEB_REMIX",
                "clientVersion": client_version,
                "hl": "en",
                "gl": "US",
            }
            if visitor_data:
                client["visitorData"] = visitor_data
            headers = {
                "Content-Type": "application/json",
                "Origin": "https://music.youtube.com",
                "Referer": ref.url,
                "X-Youtube-Client-Name": "67",
                "X-Youtube-Client-Version": client_version,
            }
            if visitor_data:
                headers["X-Goog-Visitor-Id"] = visitor_data
            payload = {
                "context": {"client": client},
                "continuation": token,
            }
            response = self._request(
                "POST",
                f"https://music.youtube.com/youtubei/v1/browse?key={api_key}",
                "YouTube Music",
                {"music.youtube.com"},
                json=payload,
                headers=headers,
            )
            contents = _youtube_continuation_items(self._json(response, "YouTube Music"), ref.id)
            if not contents:
                raise SourceError("Pagination YouTube Music indisponible : import annulé")
        if token and len(tracks) < MAX_TRACKS:
            raise SourceError("Pagination YouTube Music incomplète : import annulé")
        if not tracks:
            raise SourceError("La playlist YouTube Music est vide ou indisponible")
        return SourcePlaylist(name, "youtube", ref.url, tracks[:MAX_TRACKS], warnings)


def fetch_source_playlist(ref: SourceRef) -> SourcePlaylist:
    return SourceFetcher().fetch(ref)
