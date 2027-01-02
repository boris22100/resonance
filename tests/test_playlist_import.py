import threading
from pathlib import Path

import pytest

import app.playlist_import as playlist_import
from app.playlist_destinations import CreatedPlaylist, DestinationError, DestinationTrack
from app.playlist_import import PlaylistImportError, choose_match, explain_no_match, import_playlist, normalize_text
from app.playlist_sources import SourceError, SourcePlaylist, SourceRef, SourceTrack


REF = SourceRef("deezer", "123", "https://api.deezer.com/playlist/123")


def source_track(index=0, **kwargs):
    values = {
        "title": f"Titre {index}",
        "artist": "Artiste",
        "duration_ms": 180000,
        "isrc": f"FRABC{index:07d}",
        "source_id": str(index),
    }
    values.update(kwargs)
    return SourceTrack(**values)


def source_playlist(tracks):
    return SourcePlaylist("Mix source", "deezer", REF.url, tracks)


class FakeDestination:
    def __init__(self, tracks=None, search_results=None):
        self.tracks = tracks
        self.search_results = search_results
        self.events = []
        self.searches = []
        self.adds = []
        self.created = None
        self.fail_search = False
        self.fail_create = False
        self.fail_add_call = None

    def search(self, track):
        self.searches.append(track)
        self.events.append(("search", track.source_id))
        if self.fail_search:
            raise DestinationError("recherche refusée")
        if self.search_results is not None:
            return self.search_results(track)
        return [DestinationTrack(
            id=track.source_id,
            title=track.title,
            artist=track.artist,
            duration_ms=track.duration_ms,
            isrc=track.isrc,
        )]

    def create_playlist(self, name, description):
        self.events.append(("create", name))
        if self.fail_create:
            raise DestinationError("création refusée")
        self.created = (name, description)
        return CreatedPlaylist("destination-id", "https://destination.example/playlist/id")

    def add_tracks(self, playlist_id, track_ids, offset):
        self.events.append(("add", offset))
        if self.fail_add_call == len(self.adds):
            raise DestinationError("ajout refusé")
        self.adds.append((playlist_id, track_ids, offset))
        return len(track_ids)


def run_import(destination, tracks, **kwargs):
    return import_playlist(
        REF,
        "tidal",
        kwargs.pop("requested_name", None),
        Path("unused-tidal-auth"),
        Path("unused-qobuz-config"),
        fetcher=lambda ref: source_playlist(tracks),
        destination=destination,
        delay=kwargs.pop("delay", 0),
        **kwargs,
    )


def test_normalize_text_preserves_unicode_and_removes_accents():
    assert normalize_text("  Björk & Sigur Rós! ") == "bjork and sigur ros"
    assert normalize_text("ヨルシカ — 太陽") == "ヨルシカ 太陽"


def test_unique_exact_isrc_wins_over_metadata():
    source = source_track(isrc="FRABC1234567")
    exact = DestinationTrack("exact", "Autre titre", "Autre artiste", isrc="fr abc 1234567")
    other = DestinationTrack("other", source.title, source.artist, source.duration_ms)
    match, reason = choose_match(source, [other, exact])
    assert match == exact
    assert reason == ""


def test_multiple_exact_isrc_matches_are_ambiguous():
    source = source_track(isrc="FRABC1234567")
    candidates = [
        DestinationTrack("1", "Titre", "Artiste", isrc="FRABC1234567"),
        DestinationTrack("2", "Titre", "Artiste", isrc="FRABC1234567"),
    ]
    match, reason = choose_match(source, candidates)
    assert match is None
    assert reason == "ISRC ambigu"
    _, _, alternatives = playlist_import.choose_match_with_alternatives(source, candidates)
    assert alternatives == candidates


def test_metadata_match_requires_artist_title_score_and_duration():
    source = source_track(isrc=None, title="Chanson", artist="Artiste", duration_ms=180000)
    good = DestinationTrack("good", "Chanson", "Artiste", 181000)
    match, reason = choose_match(source, [good])
    assert match == good and reason == ""
    too_long = DestinationTrack("long", "Chanson", "Artiste", 190000)
    match, reason = choose_match(source, [too_long])
    assert match is None and reason == "Aucune correspondance fiable"
    wrong_artist = DestinationTrack("wrong", "Chanson", "Quelqu’un d’autre", 180000)
    match, reason = choose_match(source, [wrong_artist])
    assert match is None and reason == "Aucune correspondance fiable"


def test_no_match_explanation_distinguishes_catalog_title_artist_and_duration():
    source = source_track(isrc=None, title="Chanson", artist="Artiste", duration_ms=180000)
    assert explain_no_match(source, []) == "Aucune correspondance fiable : aucun résultat dans le catalogue"
    assert explain_no_match(source, [
        DestinationTrack("title", "Autre titre", "Artiste", 180000),
    ]) == "Aucune correspondance fiable : titre trop différent"
    assert explain_no_match(source, [
        DestinationTrack("artist", "Chanson", "Quelqu’un d’autre", 180000),
    ]) == "Aucune correspondance fiable : artiste trop différent"
    assert explain_no_match(source, [
        DestinationTrack("duration", "Chanson", "Artiste", 190000),
    ]) == "Aucune correspondance fiable : durée trop différente"


def test_close_metadata_scores_are_ambiguous():
    source = source_track(isrc=None, title="Chanson", artist="Artiste")
    candidates = [
        DestinationTrack("1", "Chanson", "Artiste", 180000),
        DestinationTrack("2", "Chanson", "Artiste", 180000),
    ]
    match, reason = choose_match(source, candidates)
    assert match is None
    assert reason == "Correspondance ambiguë"


def test_ambiguous_review_exposes_all_eligible_candidates():
    source = SourceTrack("Forever and Ever, Amen", "Randy Travis", 212640)
    candidates = [
        DestinationTrack("live", "Forever and Ever, Amen", "Randy Travis", 212640),
        DestinationTrack("remaster", "Forever and Ever, Amen", "Randy Travis", 212640),
        DestinationTrack("original", "Forever and Ever, Amen", "Randy Travis", 216000),
    ]
    match, reason, alternatives = playlist_import.choose_match_with_alternatives(source, candidates)
    assert match is None
    assert reason == "Correspondance ambiguë"
    assert [candidate.id for candidate in alternatives] == ["live", "remaster", "original"]
    assert choose_match(source, candidates) == (None, "Correspondance ambiguë")


def test_featuring_suffixes_match_existing_base_tracks():
    cases = [
        (
            SourceTrack("Knee Deep (feat. Jimmy Buffett)", "Zac Brown Band, Jimmy Buffett", 203173),
            DestinationTrack("knee", "Knee Deep", "Zac Brown Band", 203173),
        ),
        (
            SourceTrack("I Had Some Help (Feat. Morgan Wallen)", "Post Malone, Morgan Wallen", 178205),
            DestinationTrack("help", "I Had Some Help", "Post Malone", 178205),
        ),
        (
            SourceTrack("Bullets & Blades (feat. Kehlani)", "Shaboozey, Kehlani", 195952),
            DestinationTrack("bullets", "Bullets and Blades", "Shaboozey", 195952),
        ),
    ]
    for source, candidate in cases:
        match, reason = choose_match(source, [candidate])
        assert match == candidate, (source.title, reason)


def test_featuring_normalization_keeps_artist_and_duration_guards():
    source = SourceTrack("Knee Deep (feat. Jimmy Buffett)", "Zac Brown Band, Jimmy Buffett", 203173)
    wrong_guest = DestinationTrack("guest", "Knee Deep", "Zac Brown Band, Someone Else", 203173)
    assert choose_match(source, [wrong_guest])[0] is None
    assert "artiste trop différent" in explain_no_match(source, [wrong_guest])
    wrong_title_guest = DestinationTrack("title-guest", "Knee Deep (feat. Someone Else)", "Zac Brown Band", 203173)
    assert choose_match(source, [wrong_title_guest])[0] is None
    wrong_artist = DestinationTrack("artist", "Knee Deep", "Another Artist", 203173)
    assert choose_match(source, [wrong_artist])[0] is None
    wrong_duration = DestinationTrack("duration", "Knee Deep", "Zac Brown Band", 210000)
    assert choose_match(source, [wrong_duration])[0] is None
    assert "durée trop différente" in explain_no_match(source, [wrong_duration])


def test_user_can_approve_an_ambiguous_match():
    source = source_track(isrc=None, title="Chanson", artist="Artiste", duration_ms=180000)
    candidates = [
        DestinationTrack("1", "Chanson", "Artiste", 180000),
        DestinationTrack("2", "Chanson", "Artiste", 180000),
    ]
    destination = FakeDestination(search_results=lambda track: candidates)
    reviews = []

    def review(track, options, reason):
        reviews.append((track, options, reason))
        return options[1]

    result = run_import(destination, [source], review_handler=review)
    assert result["matched_count"] == 1
    assert result["added_count"] == 1
    assert result["unmatched"] == []
    assert destination.adds[0][1] == ["2"]
    assert reviews[0][2] == "Correspondance ambiguë"


def test_import_pauses_before_creation_until_user_reviews():
    source = source_track(isrc=None, title="Chanson", artist="Artiste", duration_ms=180000)
    candidates = [
        DestinationTrack("1", "Chanson", "Artiste", 180000),
        DestinationTrack("2", "Chanson", "Artiste", 180000),
    ]
    destination = FakeDestination(search_results=lambda track: candidates)
    entered = threading.Event()
    release = threading.Event()
    outcome = {}

    def review(track, options, reason):
        entered.set()
        assert release.wait(2)
        return options[0]

    def run():
        try:
            outcome["result"] = run_import(destination, [source], review_handler=review)
        except Exception as exc:
            outcome["error"] = exc

    thread = threading.Thread(target=run)
    thread.start()
    try:
        assert entered.wait(2)
        assert destination.created is None
        assert destination.adds == []
    finally:
        release.set()
        thread.join(2)
    assert not thread.is_alive()
    assert "error" not in outcome
    assert outcome["result"]["added_count"] == 1
    assert destination.created is not None


def test_user_can_reject_an_ambiguous_match_without_blocking_reliable_tracks():
    tracks = [
        source_track(1, isrc=None, title="Fiable", artist="Artiste", duration_ms=180000),
        source_track(2, isrc=None, title="Ambigu", artist="Artiste", duration_ms=180000),
    ]

    def results(track):
        if track.title == "Fiable":
            return [DestinationTrack("reliable", track.title, track.artist, track.duration_ms)]
        return [
            DestinationTrack("ambiguous-1", track.title, track.artist, track.duration_ms),
            DestinationTrack("ambiguous-2", track.title, track.artist, track.duration_ms),
        ]

    destination = FakeDestination(search_results=results)
    result = run_import(destination, tracks, review_handler=lambda track, options, reason: None)
    assert result["matched_count"] == 1
    assert result["added_count"] == 1
    assert result["unmatched"][0]["reason"] == "Ignoré par l’utilisateur"
    assert destination.adds[0][1] == ["reliable"]


def test_unicode_metadata_can_match():
    source = SourceTrack("太陽", "ヨルシカ", 180000)
    candidate = DestinationTrack("1", "太陽", "ヨルシカ", 180000)
    match, reason = choose_match(source, [candidate])
    assert match == candidate and reason == ""


def test_successful_import_searches_everything_then_creates_and_batches_by_100(tmp_path):
    tracks = [source_track(index) for index in range(205)]
    destination = FakeDestination()
    progress = []
    result = run_import(destination, tracks, requested_name="  Mon mix\n", progress=progress.append)
    assert result["source_count"] == 205
    assert result["matched_count"] == 205
    assert result["unmatched_count"] == 0
    assert result["added_count"] == 205
    assert result["destination"] == {
        "provider": "tidal",
        "id": "destination-id",
        "url": "https://destination.example/playlist/id",
        "name": "Mon mix",
    }
    assert destination.created[0] == "Mon mix"
    assert [len(add[1]) for add in destination.adds] == [100, 100, 5]
    assert [add[2] for add in destination.adds] == [0, 100, 200]
    create_index = destination.events.index(("create", "Mon mix"))
    assert create_index == 205
    assert all(event[0] == "search" for event in destination.events[:create_index])
    assert progress[-1] == "205/205 titres ajoutés"


def test_zero_reliable_match_never_creates_a_playlist():
    destination = FakeDestination(search_results=lambda track: [])
    with pytest.raises(PlaylistImportError, match="aucune playlist créée") as caught:
        run_import(destination, [source_track(1), source_track(2)])
    assert caught.value.result["matched_count"] == 0
    assert caught.value.result["unmatched_count"] == 2
    assert {item["reason"] for item in caught.value.result["unmatched"]} == {
        "Aucune correspondance fiable : aucun résultat dans le catalogue",
    }
    assert destination.created is None
    assert destination.adds == []


def test_duplicate_destination_track_is_reported_and_added_once():
    tracks = [
        source_track(1, isrc=None, title="Meme", source_id="source1"),
        source_track(2, isrc=None, title="Meme", source_id="source2"),
    ]
    destination = FakeDestination(search_results=lambda track: [
        DestinationTrack("same-id", "Meme", "Artiste", 180000),
    ])
    result = run_import(destination, tracks)
    assert result["matched_count"] == 1
    assert result["added_count"] == 1
    assert result["unmatched"][0]["reason"] == "Doublon ignoré"
    assert destination.adds[0][1] == ["same-id"]


def test_failure_after_creation_preserves_destination_and_report():
    destination = FakeDestination()
    destination.fail_add_call = 0
    with pytest.raises(PlaylistImportError, match="Playlist créée, mais ajout interrompu") as caught:
        run_import(destination, [source_track(1)])
    result = caught.value.result
    assert result["destination"]["id"] == "destination-id"
    assert result["matched_count"] == 1
    assert result["added_count"] == 0
    assert result["error"] == "ajout refusé"


def test_partial_add_failure_preserves_completed_batch_count():
    destination = FakeDestination()
    destination.fail_add_call = 1
    with pytest.raises(PlaylistImportError) as caught:
        run_import(destination, [source_track(index) for index in range(101)])
    assert caught.value.result["added_count"] == 100
    assert caught.value.result["destination"]["id"] == "destination-id"
    assert len(destination.adds) == 1


def test_create_failure_does_not_add_tracks():
    destination = FakeDestination()
    destination.fail_create = True
    with pytest.raises(PlaylistImportError, match="Création impossible") as caught:
        run_import(destination, [source_track(1)])
    assert "destination" not in caught.value.result
    assert destination.adds == []


def test_search_failure_does_not_create_playlist():
    destination = FakeDestination()
    destination.fail_search = True
    with pytest.raises(PlaylistImportError, match="Recherche tidal interrompue") as caught:
        run_import(destination, [source_track(1)])
    assert caught.value.result["matched_count"] == 0
    assert destination.created is None


def test_source_error_is_reported_before_destination_creation():
    destination = FakeDestination()

    def fail_fetch(ref):
        raise SourceError("playlist privée")

    with pytest.raises(PlaylistImportError, match="playlist privée"):
        import_playlist(
            REF, "tidal", None, Path("unused"), Path("unused"),
            fetcher=fail_fetch, destination=destination, delay=0,
        )
    assert destination.searches == []
    assert destination.created is None


def test_default_delay_is_120_ms_between_searches(monkeypatch):
    sleeps = []
    monkeypatch.setattr(playlist_import.time, "sleep", sleeps.append)
    destination = FakeDestination()
    tracks = [source_track(1), source_track(2), source_track(3)]
    import_playlist(
        REF, "tidal", None, Path("unused"), Path("unused"),
        fetcher=lambda ref: source_playlist(tracks), destination=destination,
    )
    assert sleeps == [0.12, 0.12]


def test_import_caps_source_at_500_tracks():
    destination = FakeDestination()
    result = run_import(destination, [source_track(index) for index in range(501)])
    assert result["source_count"] == 500
    assert result["matched_count"] == 500
    assert len(destination.searches) == 500
    assert "500 premiers titres" in result["warnings"][-1]
    assert [len(add[1]) for add in destination.adds] == [100, 100, 100, 100, 100]
