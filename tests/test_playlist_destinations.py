import json

import pytest

import app.playlist_destinations as destinations
from app.playlist_destinations import (
    DestinationError,
    QobuzDestination,
    TidalDestination,
)
from app.playlist_sources import SourceTrack


class FakeResponse:
    def __init__(self, status_code=200, payload=None, content=b"", headers=None):
        if payload is not None:
            content = json.dumps(payload).encode()
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}

    def json(self):
        return json.loads(self.content)


class FakeSession:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []
        self.headers = {}

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def tidal_destination(tmp_path, *responses):
    auth_path = tmp_path / "auth.json"
    auth_path.write_text(json.dumps({"token": "tidal-test-token", "country_code": "FR"}))
    session = FakeSession(*responses)
    return TidalDestination(auth_path, session), session


def qobuz_destination(tmp_path, *responses):
    config_path = tmp_path / "config.ini"
    config_path.write_text("[qobuz]\napp_id = 123456789\nauth_token = qobuz-test-token\n")
    session = FakeSession(*responses)
    return QobuzDestination(config_path, session), session


def test_tidal_search_contract_and_track_parsing(tmp_path):
    destination, session = tidal_destination(tmp_path, FakeResponse(payload={
        "tracks": {"items": [{
            "id": 42,
            "title": "Chanson",
            "version": "Remix",
            "artist": {"name": "Artiste"},
            "duration": 178,
            "isrc": "FRABC1234567",
        }]},
    }))
    tracks = destination.search(SourceTrack("Chanson", "Artiste"))
    assert len(tracks) == 1
    assert tracks[0].id == "42"
    assert tracks[0].title == "Chanson (Remix)"
    assert tracks[0].artist == "Artiste"
    assert tracks[0].duration_ms == 178000
    assert tracks[0].isrc == "FRABC1234567"
    method, url, kwargs = session.calls[0]
    assert method == "GET"
    assert url == "https://api.tidal.com/v1/search"
    assert kwargs["params"] == {"countryCode": "FR", "query": "Artiste Chanson", "limit": 10}
    assert kwargs["allow_redirects"] is False
    assert session.headers["Authorization"] == "Bearer tidal-test-token"


def test_tidal_track_keeps_primary_and_featured_artists():
    track = destinations._tidal_track({
        "id": 42,
        "title": "Chanson",
        "artist": {"name": "Artiste"},
        "artists": [{"name": "Artiste"}, {"name": "Invité"}],
        "duration": 178,
    })
    assert track is not None
    assert track.artist == "Artiste, Invité"


def test_tidal_create_and_add_contracts(tmp_path):
    destination, session = tidal_destination(
        tmp_path,
        FakeResponse(payload={"data": {"uuid": "playlist/id"}}),
        FakeResponse(payload={"uuid": "playlist/id", "numberOfTracks": 100}, headers={"ETag": '"revision-1"'}),
        FakeResponse(payload={"addedItemIds": ["item1", "item2"]}),
    )
    created = destination.create_playlist("Mix privé", "Description")
    assert created.id == "playlist/id"
    assert created.url == "https://tidal.com/browse/playlist/playlist%2Fid"
    method, url, kwargs = session.calls[0]
    assert method == "PUT"
    assert url == "https://api.tidal.com/v2/my-collection/playlists/folders/create-playlist"
    assert kwargs["params"] == {"name": "Mix privé", "description": "Description", "folderId": "root"}
    added = destination.add_tracks(created.id, ["1", "2"], 100)
    assert added == 2
    method, url, kwargs = session.calls[1]
    assert method == "GET"
    assert url == "https://api.tidal.com/v1/playlists/playlist%2Fid"
    assert kwargs["params"] == {"countryCode": "FR"}
    method, url, kwargs = session.calls[2]
    assert method == "POST"
    assert url == "https://api.tidal.com/v1/playlists/playlist%2Fid/items"
    assert kwargs["params"] == {"countryCode": "FR", "limit": 2}
    assert kwargs["headers"] == {"If-None-Match": '"revision-1"'}
    assert kwargs["data"] == {
        "onArtifactNotFound": "SKIP",
        "trackIds": "1,2",
        "toIndex": 100,
        "onDupes": "SKIP",
    }


def test_tidal_add_refreshes_etag_after_precondition_failure(tmp_path, monkeypatch):
    destination, session = tidal_destination(
        tmp_path,
        FakeResponse(payload={"uuid": "playlist-id"}, headers={"ETag": '"stale"'}),
        FakeResponse(status_code=412),
        FakeResponse(payload={"uuid": "playlist-id"}, headers={"etag": '"fresh"'}),
        FakeResponse(payload={"addedItemIds": ["item1"]}),
    )
    sleeps = []
    monkeypatch.setattr(destinations.time, "sleep", sleeps.append)
    assert destination.add_tracks("playlist-id", ["1"], 0) == 1
    assert sleeps == [0.25]
    assert len(session.calls) == 4
    assert session.calls[1][2]["headers"] == {"If-None-Match": '"stale"'}
    assert session.calls[3][2]["headers"] == {"If-None-Match": '"fresh"'}


def test_tidal_add_stops_after_three_precondition_failures(tmp_path, monkeypatch):
    destination, session = tidal_destination(
        tmp_path,
        FakeResponse(payload={"uuid": "playlist-id"}, headers={"ETag": '"revision-1"'}),
        FakeResponse(status_code=412),
        FakeResponse(payload={"uuid": "playlist-id"}, headers={"ETag": '"revision-2"'}),
        FakeResponse(status_code=412),
        FakeResponse(payload={"uuid": "playlist-id"}, headers={"ETag": '"revision-3"'}),
        FakeResponse(status_code=412),
    )
    sleeps = []
    monkeypatch.setattr(destinations.time, "sleep", sleeps.append)
    with pytest.raises(DestinationError, match="HTTP 412"):
        destination.add_tracks("playlist-id", ["1"], 0)
    assert sleeps == [0.25, 0.5]
    assert len(session.calls) == 6


def test_tidal_add_does_not_retry_other_errors(tmp_path):
    destination, session = tidal_destination(
        tmp_path,
        FakeResponse(payload={"uuid": "playlist-id"}, headers={"ETag": '"revision"'}),
        FakeResponse(status_code=400),
    )
    with pytest.raises(DestinationError, match="HTTP 400"):
        destination.add_tracks("playlist-id", ["1"], 0)
    assert len(session.calls) == 2


def test_tidal_add_requires_playlist_revision(tmp_path):
    destination, session = tidal_destination(
        tmp_path,
        FakeResponse(payload={"uuid": "playlist-id"}),
    )
    with pytest.raises(DestinationError, match="révision"):
        destination.add_tracks("playlist-id", ["1"], 0)
    assert len(session.calls) == 1


def test_tidal_refreshes_once_on_unauthorized(tmp_path, monkeypatch):
    destination, session = tidal_destination(
        tmp_path,
        FakeResponse(status_code=401),
        FakeResponse(payload={"tracks": {"items": []}}),
    )
    refreshed = []

    def refresh():
        refreshed.append(True)
        session.headers["Authorization"] = "Bearer refreshed-test-token"

    monkeypatch.setattr(destination, "_refresh", refresh)
    assert destination.search(SourceTrack("Titre", "Artiste")) == []
    assert refreshed == [True]
    assert len(session.calls) == 2


def test_tidal_does_not_retry_indefinitely(tmp_path, monkeypatch):
    destination, session = tidal_destination(
        tmp_path,
        FakeResponse(status_code=401),
        FakeResponse(status_code=401),
    )
    monkeypatch.setattr(destination, "_refresh", lambda: None)
    with pytest.raises(DestinationError, match="reconnectez le compte"):
        destination.search(SourceTrack("Titre", "Artiste"))
    assert len(session.calls) == 2


def test_qobuz_search_contract_and_track_parsing(tmp_path):
    destination, session = qobuz_destination(tmp_path, FakeResponse(payload={
        "tracks": {"items": [
            {
                "id": 42,
                "title": "Chanson",
                "version": "Live",
                "performer": {"name": "Artiste"},
                "duration": 178,
                "isrc": "FRABC1234567",
            },
            {"id": 43, "title": "Indisponible", "streamable": False},
        ]},
    }))
    tracks = destination.search(SourceTrack("Chanson", "Artiste"))
    assert len(tracks) == 1
    assert tracks[0].title == "Chanson (Live)"
    assert tracks[0].artist == "Artiste"
    assert tracks[0].duration_ms == 178000
    method, url, kwargs = session.calls[0]
    assert method == "GET"
    assert url == "https://www.qobuz.com/api.json/0.2/track/search"
    assert kwargs["params"] == {
        "query": "Artiste Chanson",
        "limit": 5,
        "offset": 0,
        "app_id": "123456789",
    }
    assert kwargs["allow_redirects"] is False
    assert session.headers["X-App-Id"] == "123456789"
    assert session.headers["X-User-Auth-Token"] == "qobuz-test-token"


def test_qobuz_creates_private_playlist_and_adds_comma_separated_tracks(tmp_path):
    destination, session = qobuz_destination(
        tmp_path,
        FakeResponse(payload={"id": 987}),
        FakeResponse(payload={"status": "success"}),
    )
    created = destination.create_playlist("Mix privé", "Description")
    assert created.id == "987"
    assert created.url == "https://play.qobuz.com/playlist/987"
    method, url, kwargs = session.calls[0]
    assert method == "POST"
    assert url == "https://www.qobuz.com/api.json/0.2/playlist/create"
    assert kwargs["data"] == {
        "app_id": "123456789",
        "is_public": "false",
        "is_collaborative": "false",
        "name": "Mix privé",
        "description": "Description",
    }
    assert destination.add_tracks(created.id, ["1", "2"], 100) == 2
    method, url, kwargs = session.calls[1]
    assert method == "POST"
    assert url == "https://www.qobuz.com/api.json/0.2/playlist/addTracks"
    assert kwargs["data"] == {
        "app_id": "123456789",
        "playlist_id": "987",
        "track_ids": "1,2",
    }


def test_qobuz_requires_app_id_and_token(tmp_path):
    config_path = tmp_path / "config.ini"
    config_path.write_text("[qobuz]\nauth_token = qobuz-test-token\n")
    with pytest.raises(DestinationError, match="Connectez d’abord"):
        QobuzDestination(config_path, FakeSession())


def test_destination_errors_do_not_disclose_response_body_or_credentials(tmp_path):
    destination, _ = qobuz_destination(
        tmp_path,
        FakeResponse(status_code=400, content=b'{"error":"private-response-body"}'),
    )
    with pytest.raises(DestinationError) as caught:
        destination.search(SourceTrack("Titre", "Artiste"))
    message = str(caught.value)
    assert "private-response-body" not in message
    assert "qobuz-test-token" not in message
    assert "123456789" not in message


def test_qobuz_http_200_error_payload_is_not_treated_as_empty_search(tmp_path):
    destination, _ = qobuz_destination(
        tmp_path,
        FakeResponse(payload={"status": "error", "message": "private-response-body"}),
    )
    with pytest.raises(DestinationError, match="Qobuz a refusé la requête") as caught:
        destination.search(SourceTrack("Titre", "Artiste"))
    assert "private-response-body" not in str(caught.value)


def test_destination_does_not_follow_redirects(tmp_path):
    destination, session = tidal_destination(
        tmp_path,
        FakeResponse(status_code=302, headers={"Location": "https://evil.example"}),
    )
    with pytest.raises(DestinationError, match="HTTP 302"):
        destination.search(SourceTrack("Titre", "Artiste"))
    assert len(session.calls) == 1
    assert session.calls[0][2]["allow_redirects"] is False


def test_destination_response_size_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(destinations, "MAX_RESPONSE_BYTES", 3)
    destination, _ = tidal_destination(tmp_path, FakeResponse(content=b"four"))
    with pytest.raises(DestinationError, match="trop volumineuse"):
        destination.search(SourceTrack("Titre", "Artiste"))
