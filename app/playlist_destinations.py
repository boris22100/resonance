import configparser
import json
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import requests

from app.playlist_sources import SourceTrack

MAX_RESPONSE_BYTES = 5_000_000


class DestinationError(ValueError):
    pass


@dataclass(frozen=True)
class DestinationTrack:
    id: str
    title: str
    artist: str
    duration_ms: int | None = None
    isrc: str | None = None


@dataclass(frozen=True)
class CreatedPlaylist:
    id: str
    url: str


class Destination:
    service = "Service"

    def __init__(self, session: requests.Session | None = None):
        self.session = session or requests.Session()

    def _send(self, method: str, url: str, **kwargs):
        kwargs.setdefault("timeout", 30)
        kwargs.setdefault("allow_redirects", False)
        try:
            response = self.session.request(method, url, **kwargs)
        except requests.RequestException:
            raise DestinationError(f"{self.service} inaccessible") from None
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise DestinationError(f"Réponse {self.service} trop volumineuse")
        return response

    def _unauthorized(self):
        raise DestinationError(f"Session {self.service} expirée ou refusée : reconnectez le compte")

    def _validate(self, response):
        if response.status_code == 401:
            self._unauthorized()
        if not 200 <= response.status_code < 300:
            raise DestinationError(f"{self.service} : HTTP {response.status_code}")
        return response

    def _request(self, method: str, url: str, **kwargs):
        return self._validate(self._send(method, url, **kwargs))

    def _json(self, response) -> dict:
        if not response.content:
            return {}
        try:
            payload = response.json()
        except ValueError:
            raise DestinationError(f"Réponse {self.service} illisible") from None
        return payload if isinstance(payload, dict) else {}

    def search(self, track: SourceTrack) -> list[DestinationTrack]:
        raise NotImplementedError

    def create_playlist(self, name: str, description: str) -> CreatedPlaylist:
        raise NotImplementedError

    def add_tracks(self, playlist_id: str, track_ids: list[str], offset: int) -> int:
        raise NotImplementedError


def _versioned_title(title: str, version: str | None) -> str:
    title = (title or "").strip()
    version = (version or "").strip()
    if version and version.casefold() not in title.casefold():
        return f"{title} ({version})".strip()
    return title


def _seconds_ms(value) -> int | None:
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return None
    return seconds * 1000 if seconds > 0 else None


def _tidal_track(item: dict) -> DestinationTrack | None:
    if not item.get("id"):
        return None
    primary_artist = (item.get("artist") or {}).get("name")
    artists = [primary_artist.strip()] if primary_artist and primary_artist.strip() else []
    for entry in item.get("artists") or []:
        name = (entry.get("name") or "").strip()
        if name and name not in artists:
            artists.append(name)
    artist = ", ".join(artists)
    return DestinationTrack(
        id=str(item["id"]),
        title=_versioned_title(item.get("title") or "", item.get("version")),
        artist=(artist or "").strip(),
        duration_ms=_seconds_ms(item.get("duration")),
        isrc=item.get("isrc") or None,
    )


class TidalDestination(Destination):
    service = "Tidal"

    def __init__(self, auth_path: Path, session: requests.Session | None = None):
        super().__init__(session)
        self.auth_path = Path(auth_path)
        try:
            data = json.loads(self.auth_path.read_text())
        except (OSError, ValueError):
            raise DestinationError("Connectez d’abord un compte Tidal") from None
        self.token = data.get("token")
        self.country_code = data.get("country_code") or "US"
        if not self.token:
            raise DestinationError("Connectez d’abord un compte Tidal")
        self.session.headers.update({
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
        })

    def _refresh(self):
        try:
            from tiddl.cli.utils.auth.core import load_auth_data, save_auth_data
            from tiddl.core.auth import AuthAPI

            auth = load_auth_data(self.auth_path)
            if not auth.refresh_token:
                raise ValueError
            response = AuthAPI().refresh_token(auth.refresh_token)
            auth.token = response.access_token
            auth.expires_at = int(time.time()) + response.expires_in
            save_auth_data(auth, self.auth_path)
            self.token = auth.token
        except Exception:
            raise DestinationError("Session Tidal expirée : reconnectez le compte") from None
        self.session.headers.update({"Authorization": f"Bearer {self.token}"})

    def _request_response(self, method: str, url: str, _retry=True, **kwargs):
        response = self._send(method, url, **kwargs)
        if response.status_code == 401 and _retry:
            self._refresh()
            return self._request_response(method, url, _retry=False, **kwargs)
        return response

    def _request(self, method: str, url: str, _retry=True, **kwargs):
        return self._validate(self._request_response(method, url, _retry=_retry, **kwargs))

    def search(self, track: SourceTrack) -> list[DestinationTrack]:
        query = f"{track.artist} {track.title}".strip()[:200]
        response = self._request(
            "GET",
            "https://api.tidal.com/v1/search",
            params={"countryCode": self.country_code, "query": query, "limit": 10},
        )
        payload = self._json(response)
        items = (payload.get("tracks") or {}).get("items") or []
        return [candidate for item in items if (candidate := _tidal_track(item)) is not None]

    def create_playlist(self, name: str, description: str) -> CreatedPlaylist:
        response = self._request(
            "PUT",
            "https://api.tidal.com/v2/my-collection/playlists/folders/create-playlist",
            params={"name": name, "description": description, "folderId": "root"},
        )
        data = self._json(response).get("data") or {}
        playlist_id = data.get("uuid") or data.get("id")
        if not playlist_id:
            raise DestinationError("Tidal n’a pas retourné l’identifiant de la playlist")
        playlist_id = str(playlist_id)
        return CreatedPlaylist(playlist_id, f"https://tidal.com/browse/playlist/{quote(playlist_id, safe='')}")

    def _playlist_etag(self, playlist_id: str) -> str:
        response = self._request(
            "GET",
            f"https://api.tidal.com/v1/playlists/{quote(playlist_id, safe='')}",
            params={"countryCode": self.country_code},
        )
        etag = response.headers.get("ETag") or response.headers.get("etag")
        if not etag:
            raise DestinationError("Tidal n’a pas retourné la révision de la playlist")
        return etag

    def add_tracks(self, playlist_id: str, track_ids: list[str], offset: int) -> int:
        if not track_ids:
            return 0
        url = f"https://api.tidal.com/v1/playlists/{quote(playlist_id, safe='')}/items"
        for attempt in range(3):
            etag = self._playlist_etag(playlist_id)
            response = self._request_response(
                "POST",
                url,
                params={"countryCode": self.country_code, "limit": len(track_ids)},
                data={
                    "onArtifactNotFound": "SKIP",
                    "trackIds": ",".join(track_ids),
                    "toIndex": offset,
                    "onDupes": "SKIP",
                },
                headers={"If-None-Match": etag},
            )
            if response.status_code == 412 and attempt < 2:
                time.sleep(0.25 * (2 ** attempt))
                continue
            self._validate(response)
            payload = self._json(response)
            added = payload.get("addedItemIds")
            return len(added) if isinstance(added, list) else len(track_ids)
        raise DestinationError("Tidal : HTTP 412")


def _qobuz_track(item: dict) -> DestinationTrack | None:
    if not item.get("id") or item.get("streamable") is False:
        return None
    performer = item.get("performer") or {}
    artist = performer.get("name")
    if not artist:
        album_artist = (item.get("album") or {}).get("artist") or {}
        artist = album_artist.get("name")
    if not artist:
        artists = item.get("artists") or []
        artist = ", ".join((entry.get("name") or "") for entry in artists if entry.get("name"))
    if not artist:
        artist = item.get("performers") or ""
    return DestinationTrack(
        id=str(item["id"]),
        title=_versioned_title(item.get("title") or "", item.get("version")),
        artist=(artist or "").strip(),
        duration_ms=_seconds_ms(item.get("duration")),
        isrc=item.get("isrc") or None,
    )


class QobuzDestination(Destination):
    service = "Qobuz"
    api_root = "https://www.qobuz.com/api.json/0.2"

    def __init__(self, config_path: Path, session: requests.Session | None = None):
        super().__init__(session)
        config = configparser.ConfigParser(interpolation=None)
        try:
            with Path(config_path).open(encoding="utf-8") as file:
                config.read_file(file)
            section = "qobuz" if config.has_section("qobuz") else "DEFAULT"
            self.app_id = config.get(section, "app_id", fallback="").strip()
            self.token = config.get(section, "auth_token", fallback="").strip()
        except (OSError, configparser.Error):
            raise DestinationError("Connectez d’abord un compte Qobuz") from None
        if not self.app_id or not self.token:
            raise DestinationError("Connectez d’abord un compte Qobuz")
        self.session.headers.update({
            "X-App-Id": self.app_id,
            "X-User-Auth-Token": self.token,
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        })

    def _json(self, response) -> dict:
        payload = super()._json(response)
        if payload.get("error") or payload.get("status") == "error":
            raise DestinationError("Qobuz a refusé la requête")
        return payload

    def search(self, track: SourceTrack) -> list[DestinationTrack]:
        query = f"{track.artist} {track.title}".strip()[:200]
        response = self._request(
            "GET",
            f"{self.api_root}/track/search",
            params={"query": query, "limit": 5, "offset": 0, "app_id": self.app_id},
        )
        payload = self._json(response)
        items = (payload.get("tracks") or {}).get("items") or []
        return [candidate for item in items if (candidate := _qobuz_track(item)) is not None]

    def create_playlist(self, name: str, description: str) -> CreatedPlaylist:
        response = self._request(
            "POST",
            f"{self.api_root}/playlist/create",
            data={
                "app_id": self.app_id,
                "is_public": "false",
                "is_collaborative": "false",
                "name": name,
                "description": description,
            },
        )
        payload = self._json(response)
        if payload.get("error"):
            raise DestinationError("Qobuz a refusé la création de la playlist")
        playlist_id = payload.get("id")
        if playlist_id is None:
            raise DestinationError("Qobuz n’a pas retourné l’identifiant de la playlist")
        playlist_id = str(playlist_id)
        return CreatedPlaylist(playlist_id, f"https://play.qobuz.com/playlist/{quote(playlist_id, safe='')}")

    def add_tracks(self, playlist_id: str, track_ids: list[str], offset: int) -> int:
        if not track_ids:
            return 0
        response = self._request(
            "POST",
            f"{self.api_root}/playlist/addTracks",
            data={
                "app_id": self.app_id,
                "playlist_id": playlist_id,
                "track_ids": ",".join(track_ids),
            },
        )
        payload = self._json(response)
        if payload.get("error"):
            raise DestinationError("Qobuz a refusé l’ajout de titres")
        return len(track_ids)


def create_destination(
    provider: str,
    tidal_auth_path: Path,
    qobuz_config_path: Path,
    session: requests.Session | None = None,
) -> Destination:
    if provider == "tidal":
        return TidalDestination(tidal_auth_path, session)
    if provider == "qobuz":
        return QobuzDestination(qobuz_config_path, session)
    raise DestinationError("Destination non prise en charge")
