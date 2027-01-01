import json

import pytest

import app.playlist_sources as sources
from app.playlist_sources import (
    MAX_RESPONSE_BYTES,
    SourceError,
    SourceFetcher,
    _parse_apple,
    _parse_spotify,
    _youtube_initial_data,
    parse_source_url,
)


class FakeResponse:
    def __init__(self, status_code=200, payload=None, content=b"", url="", headers=None):
        if payload is not None:
            content = json.dumps(payload).encode()
        self.status_code = status_code
        self.content = content
        self._content = content
        self.url = url
        self.headers = headers or {}
        self.closed = False

    def iter_content(self, chunk_size):
        yield self.content

    def json(self):
        return json.loads(self.content)

    def close(self):
        self.closed = True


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
        if not response.url:
            response.url = url
        return response


def test_parse_source_url_canonicalizes_supported_public_playlists():
    cases = [
        (
            "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=abc",
            "spotify",
            "https://open.spotify.com/embed/playlist/37i9dQZF1DXcBWIGoYBM5M",
        ),
        (
            "https://music.apple.com/us/playlist/todays-hits/pl.f4d106fed2bd41149aaacabb233eb5eb?l=fr",
            "apple",
            "https://music.apple.com/us/playlist/todays-hits/pl.f4d106fed2bd41149aaacabb233eb5eb",
        ),
        (
            "https://music.apple.com/us/playlist/pl.u-V9D7aBc1234",
            "apple",
            "https://music.apple.com/us/playlist/pl.u-V9D7aBc1234",
        ),
        (
            "https://www.deezer.com/fr/playlist/1479458365?utm_source=x",
            "deezer",
            "https://api.deezer.com/playlist/1479458365",
        ),
        (
            "https://music.youtube.com/playlist?list=PLQwVIlKxHM6qv-o99iX9R85og7IzF9YS_",
            "youtube",
            "https://music.youtube.com/playlist?list=PLQwVIlKxHM6qv-o99iX9R85og7IzF9YS_&hl=en&gl=US",
        ),
    ]
    for raw, kind, canonical in cases:
        ref = parse_source_url(raw)
        assert ref.kind == kind
        assert ref.url == canonical


@pytest.mark.parametrize("url", [
    "http://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M",
    "https://open.spotify.com.evil.example/playlist/37i9dQZF1DXcBWIGoYBM5M",
    "https://user:pass@open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M",
    "https://open.spotify.com/album/37i9dQZF1DXcBWIGoYBM5M",
    "https://music.apple.com/us/playlist/library/pl.f4d106fed2bd41149aaacabb233eb5eb",
    "https://music.apple.com/us/playlist/todays-hits/pl.valid/extra",
    "https://www.deezer.com/playlist/not-a-number",
    "https://www.deezer.com.evil.example/playlist/1479458365",
    "https://music.youtube.com/playlist?list=RDQwVIlKxHM6qv-o99iX9R85og7IzF9YS_",
    "https://music.youtube.com/playlist?list=short",
    "https://example.com/playlist/1479458365",
])
def test_parse_source_url_rejects_invalid_or_unsupported_urls(url):
    with pytest.raises(SourceError):
        parse_source_url(url)


def spotify_html(track_count=1):
    tracks = [{
        "entityType": "track",
        "title": f"Titre {index}",
        "subtitle": "Artiste",
        "duration": 123000 + index,
        "uri": f"spotify:track:{index}",
    } for index in range(track_count)]
    payload = {
        "props": {"pageProps": {"state": {"data": {"entity": {
            "type": "playlist",
            "name": "Mix Spotify",
            "trackList": tracks,
        }}}}}
    }
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(payload)}</script></html>'


def test_parse_spotify_next_data():
    playlist = _parse_spotify(spotify_html(), parse_source_url(
        "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"
    ))
    assert playlist.name == "Mix Spotify"
    assert playlist.source == "spotify"
    assert len(playlist.tracks) == 1
    assert playlist.tracks[0].title == "Titre 0"
    assert playlist.tracks[0].artist == "Artiste"
    assert playlist.tracks[0].duration_ms == 123000
    assert playlist.tracks[0].source_id == "spotify:track:0"
    assert playlist.warnings == []


def test_parse_spotify_warns_about_public_embed_limit():
    playlist = _parse_spotify(spotify_html(50), parse_source_url(
        "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"
    ))
    assert len(playlist.tracks) == 50
    assert "50 premiers titres" in playlist.warnings[0]


def apple_payload():
    page = {
        "sections": [
            {"itemKind": "containerDetailHeaderLockup", "items": [{"title": "Mix Apple"}]},
            {"itemKind": "trackLockup", "items": [{
                "title": "Chanson",
                "subtitleLinks": [{"title": "Artiste A"}, {"title": "Artiste B"}],
                "duration": 225835,
                "contentDescriptor": {
                    "kind": "song",
                    "identifiers": {"storeAdamID": 12345},
                },
            }]},
        ],
        "nextPageUrl": "/us/playlist/mix/pl.abc123?offset=1",
    }
    return {"data": [{"data": page}]}


@pytest.mark.parametrize("payload", [apple_payload(), apple_payload()["data"]])
def test_parse_apple_current_and_legacy_payloads(payload):
    html = f'<script id="serialized-server-data" type="application/json">{json.dumps(payload)}</script>'
    tracks, name, next_url = _parse_apple(html)
    assert name == "Mix Apple"
    assert len(tracks) == 1
    assert tracks[0].title == "Chanson"
    assert next_url == "https://music.apple.com/us/playlist/mix/pl.abc123?offset=1"


def test_fetch_apple_follows_only_valid_pagination():
    first = FakeResponse(content=(
        f'<script id="serialized-server-data" type="application/json">{json.dumps(apple_payload())}</script>'
    ).encode())
    second_payload = apple_payload()
    second_page = second_payload["data"][0]["data"]
    second_page.pop("nextPageUrl")
    second_page["sections"][1]["items"][0]["title"] = "Chanson 2"
    second = FakeResponse(content=(
        f'<script id="serialized-server-data" type="application/json">{json.dumps(second_payload)}</script>'
    ).encode())
    session = FakeSession(first, second)
    ref = parse_source_url("https://music.apple.com/us/playlist/mix/pl.abc123")
    playlist = SourceFetcher(session).fetch(ref)
    assert playlist.name == "Mix Apple"
    assert [track.title for track in playlist.tracks] == ["Chanson", "Chanson 2"]
    assert playlist.tracks[0].artist == "Artiste A, Artiste B"
    assert playlist.tracks[0].duration_ms == 225835
    assert playlist.tracks[0].source_id == "12345"
    assert session.calls[1][1] == "https://music.apple.com/us/playlist/mix/pl.abc123?offset=1"


def test_fetch_deezer_paginates_and_normalizes_tracks():
    ref = parse_source_url("https://www.deezer.com/playlist/1479458365")
    first = FakeResponse(payload={
        "title": "Mix Deezer",
        "tracks": {
            "data": [{
                "id": 1,
                "title": "Chanson",
                "title_short": "Chanson",
                "title_version": "Remix",
                "artist": {"name": "Artiste"},
                "duration": 178,
                "isrc": "FRABC1234567",
            }],
            "next": "https://api.deezer.com/playlist/1479458365/tracks?index=1",
        },
    })
    second = FakeResponse(payload={
        "data": [{"id": 2, "title": "Autre", "artist": {"name": "Artiste 2"}, "duration": 60}],
    })
    session = FakeSession(first, second)
    playlist = SourceFetcher(session).fetch(ref)
    assert playlist.name == "Mix Deezer"
    assert len(playlist.tracks) == 2
    assert playlist.tracks[0].title == "Chanson (Remix)"
    assert playlist.tracks[0].duration_ms == 178000
    assert playlist.tracks[0].isrc == "FRABC1234567"
    assert session.calls[1][1].endswith("tracks?index=1")


def test_deezer_rejects_pagination_host_before_requesting_it():
    ref = parse_source_url("https://www.deezer.com/playlist/1479458365")
    response = FakeResponse(payload={
        "title": "Mix Deezer",
        "tracks": {
            "data": [{"id": 1, "title": "Chanson", "artist": {"name": "Artiste"}}],
            "next": "https://evil.example/playlist",
        },
    })
    session = FakeSession(response)
    with pytest.raises(SourceError, match="non autorisée"):
        SourceFetcher(session).fetch(ref)
    assert len(session.calls) == 1


def youtube_item(title, artist, duration, video_id):
    return {"musicResponsiveListItemRenderer": {
        "flexColumns": [
            {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": title}]}}},
            {"musicResponsiveListItemFlexColumnRenderer": {"text": {"simpleText": f"{artist} • Album"}}},
        ],
        "fixedColumns": [
            {"musicResponsiveListItemFixedColumnRenderer": {"text": {"simpleText": duration}}},
        ],
        "playlistItemData": {"videoId": video_id},
    }}


def youtube_continuation(token):
    return {"continuationItemRenderer": {"continuationEndpoint": {
        "continuationCommand": {"token": token},
    }}}


def escape_youtube_data(value):
    raw = json.dumps(value, separators=(",", ":"))
    return "".join(
        f"\\x{ord(char):02x}" if ord(char) < 256 else f"\\u{ord(char):04x}"
        for char in raw
    )


def youtube_html(data):
    escaped = escape_youtube_data(data)
    return (
        "<html><head><title>Playlist YouTube</title></head><body>"
        '<script>{"INNERTUBE_API_KEY":"test-key","INNERTUBE_CLIENT_VERSION":"1.2.3","visitorData":"test-visitor"}</script>'
        f"<script>initialData.push({{path: '/browse', params: JSON.parse('{{}}'), data: '{escaped}'}});</script>"
        "</body></html>"
    )


def test_fetch_youtube_hex_escaped_initial_data_and_continuation():
    ref = parse_source_url("https://music.youtube.com/playlist?list=PLQwVIlKxHM6qv-o99iX9R85og7IzF9YS_")
    initial = {
        "microformatDataRenderer": {"title": "Mix YouTube"},
        "contents": {"musicPlaylistShelfRenderer": {"contents": [
            youtube_item("Lost", "Guest Who & Kate Wild", "2:59", "video1"),
            youtube_continuation("next-token"),
        ]}},
    }
    continuation = {
        "onResponseReceivedActions": [
            {"appendContinuationItemsAction": {
                "targetId": "suggestions-shelf",
                "continuationItems": [youtube_item("Suggestion", "Autre", "3:00", "video3")],
            }},
            {"appendContinuationItemsAction": {
                "targetId": ref.id,
                "continuationItems": [youtube_item("Second", "Artiste", "1:02:03", "video2")],
            }},
        ]
    }
    session = FakeSession(
        FakeResponse(content=youtube_html(initial).encode()),
        FakeResponse(payload=continuation),
    )
    playlist = SourceFetcher(session).fetch(ref)
    assert playlist.name == "Mix YouTube"
    assert len(playlist.tracks) == 2
    assert playlist.tracks[0].title == "Lost"
    assert playlist.tracks[0].artist == "Guest Who & Kate Wild"
    assert playlist.tracks[0].duration_ms == 179000
    assert playlist.tracks[0].source_id == "video1"
    assert playlist.tracks[1].duration_ms == 3723000
    assert session.calls[0][2]["headers"]["Cookie"] == "SOCS=CAI"
    method, url, kwargs = session.calls[1]
    assert method == "POST"
    assert url == "https://music.youtube.com/youtubei/v1/browse?key=test-key"
    assert kwargs["json"]["continuation"] == "next-token"
    assert kwargs["json"]["context"]["client"]["visitorData"] == "test-visitor"
    assert kwargs["headers"]["Origin"] == "https://music.youtube.com"
    assert kwargs["headers"]["X-Goog-Visitor-Id"] == "test-visitor"
    assert kwargs["allow_redirects"] is False


def test_youtube_legacy_initial_data():
    assert _youtube_initial_data('<script>var ytInitialData = {"ok": true};</script>') == {"ok": True}


def test_source_rejects_redirect_to_another_host_before_following_it():
    session = FakeSession(FakeResponse(
        status_code=302,
        headers={"Location": "https://evil.example/playlist"},
    ))
    with pytest.raises(SourceError, match="non autorisée"):
        SourceFetcher(session)._get("https://open.spotify.com/embed/playlist/abc", "Spotify", {"open.spotify.com"})
    assert len(session.calls) == 1


def test_source_follows_same_host_https_redirect():
    session = FakeSession(
        FakeResponse(status_code=302, headers={"Location": "/final"}),
        FakeResponse(content=b"ok"),
    )
    response = SourceFetcher(session)._get("https://open.spotify.com/start", "Spotify", {"open.spotify.com"})
    assert response.content == b"ok"
    assert session.calls[1][1] == "https://open.spotify.com/final"
    assert all(call[2]["allow_redirects"] is False for call in session.calls)


def test_source_rejects_oversized_response_before_reading_body():
    response = FakeResponse(headers={"Content-Length": str(MAX_RESPONSE_BYTES + 1)})
    session = FakeSession(response)
    with pytest.raises(SourceError, match="trop volumineuse"):
        SourceFetcher(session)._get("https://api.deezer.com/playlist/1", "Deezer", {"api.deezer.com"})
    assert response.closed


def test_source_enforces_size_while_streaming(monkeypatch):
    monkeypatch.setattr(sources, "MAX_RESPONSE_BYTES", 3)
    session = FakeSession(FakeResponse(content=b"four"))
    with pytest.raises(SourceError, match="trop volumineuse"):
        SourceFetcher(session)._get("https://api.deezer.com/playlist/1", "Deezer", {"api.deezer.com"})
