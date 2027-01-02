import re
import time
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

from app.playlist_destinations import (
    Destination,
    DestinationError,
    DestinationTrack,
    create_destination,
)
from app.playlist_sources import (
    MAX_TRACKS,
    SOURCE_NAMES,
    SourceError,
    SourcePlaylist,
    SourceRef,
    SourceTrack,
    fetch_source_playlist,
)


class PlaylistImportError(ValueError):
    def __init__(self, message: str, result: dict | None = None):
        super().__init__(message)
        self.result = result or {}


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "").casefold().replace("&", " and ")
    value = "".join(char for char in value if not unicodedata.category(char).startswith("M"))
    return " ".join("".join(char if char.isalnum() else " " for char in value).split())


def _similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, left, right).ratio() if left and right else 0.0


def _normalize_isrc(value: str) -> str:
    return "".join(char for char in normalize_text(value) if char.isalnum())


_FEATURING_SUFFIX = re.compile(
    r"\s*[\(\[]\s*(?:feat\.?|featuring|ft\.?|with)\s+[^)\]]+[\)\]]\s*$",
    re.IGNORECASE,
)
_FEATURED_TITLE = re.compile(
    r"[\(\[]\s*(?:feat\.?|featuring|ft\.?|with)\s+([^)\]]+)[\)\]]",
    re.IGNORECASE,
)
_ARTIST_SEPARATOR = re.compile(r"\s*(?:,|\b(?:feat|featuring|ft|with)\b\.?)\s*", re.IGNORECASE)


def _title_forms(value: str) -> set[str]:
    value = (value or "").strip()
    forms = {normalize_text(value)}
    base = _FEATURING_SUFFIX.sub("", value).strip()
    if base != value:
        forms.add(normalize_text(base))
    return forms


def _artist_forms(value: str) -> set[str]:
    forms = {normalize_text(value)}
    primary = _ARTIST_SEPARATOR.split(value or "", maxsplit=1)[0]
    forms.add(normalize_text(primary))
    return forms


def _split_featured(value: str) -> set[str]:
    names = set()
    for name in re.split(r",|\s+&\s+|\s+and\s+", value or "", flags=re.IGNORECASE):
        normalized = normalize_text(name)
        if normalized:
            names.add(normalized)
    return names


def _featured_names(title: str, artist: str) -> set[str]:
    names = set()
    for match in _FEATURED_TITLE.finditer(title or ""):
        names.update(_split_featured(match.group(1)))
    parts = _ARTIST_SEPARATOR.split(artist or "", maxsplit=1)
    if len(parts) > 1:
        names.update(_split_featured(parts[1]))
    return names


def _featured_compatible(source: SourceTrack, candidate: DestinationTrack) -> bool:
    source_names = _featured_names(source.title, source.artist)
    candidate_names = _featured_names(candidate.title, candidate.artist)
    if source_names and candidate_names:
        return not source_names.isdisjoint(candidate_names)
    return not candidate_names or bool(source_names)


def _metadata_metrics(source: SourceTrack, candidate: DestinationTrack) -> tuple[float, float, int | None, float]:
    title_score = _similarity(normalize_text(source.title), normalize_text(candidate.title))
    artist_score = _similarity(normalize_text(source.artist), normalize_text(candidate.artist))
    if _featured_compatible(source, candidate):
        if (_title_forms(source.title) & _title_forms(candidate.title)) - {""}:
            title_score = 1.0
        if (_artist_forms(source.artist) & _artist_forms(candidate.artist)) - {""}:
            artist_score = 1.0
    duration_delta = None
    if source.duration_ms and candidate.duration_ms:
        duration_delta = abs(source.duration_ms - candidate.duration_ms)
    if duration_delta is None:
        duration_score = 0.5
    elif duration_delta <= 2000:
        duration_score = 1.0
    elif duration_delta <= 5000:
        duration_score = 0.7
    else:
        duration_score = 0.0
    score = 0.6 * title_score + 0.3 * artist_score + 0.1 * duration_score
    return title_score, artist_score, duration_delta, score


def explain_no_match(source: SourceTrack, candidates: list[DestinationTrack]) -> str:
    if not candidates:
        return "Aucune correspondance fiable : aucun résultat dans le catalogue"
    best_candidate, (title_score, artist_score, duration_delta, score) = max(
        ((candidate, _metadata_metrics(source, candidate)) for candidate in candidates),
        key=lambda item: item[1][3],
    )
    reasons = []
    if title_score < 0.88:
        reasons.append("titre trop différent")
    if artist_score < 0.70 or not _featured_compatible(source, best_candidate):
        reasons.append("artiste trop différent")
    if duration_delta is not None and duration_delta > 5000:
        reasons.append("durée trop différente")
    if not reasons and score < 0.84:
        reasons.append("similarité globale insuffisante")
    suffix = f" : {', '.join(reasons)}" if reasons else ""
    return f"Aucune correspondance fiable{suffix}"


def choose_match_with_alternatives(
    source: SourceTrack, candidates: list[DestinationTrack]
) -> tuple[DestinationTrack | None, str, list[DestinationTrack]]:
    if source.isrc:
        isrc = _normalize_isrc(source.isrc)
        exact = [candidate for candidate in candidates if candidate.isrc and _normalize_isrc(candidate.isrc) == isrc]
        if len(exact) == 1:
            return exact[0], "", []
        if len(exact) > 1:
            return None, "ISRC ambigu", exact
    scored = []
    for candidate in candidates:
        title_score, artist_score, duration_delta, score = _metadata_metrics(source, candidate)
        eligible = (
            _featured_compatible(source, candidate)
            and title_score >= 0.88
            and artist_score >= 0.70
            and score >= 0.84
            and (duration_delta is None or duration_delta <= 5000)
        )
        if eligible:
            scored.append((score, candidate))
    if not scored:
        return None, "Aucune correspondance fiable", []
    scored.sort(key=lambda item: item[0], reverse=True)
    if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.02:
        alternatives = [candidate for _, candidate in scored]
        return None, "Correspondance ambiguë", alternatives
    return scored[0][1], "", []


def choose_match(source: SourceTrack, candidates: list[DestinationTrack]) -> tuple[DestinationTrack | None, str]:
    candidate, reason, _ = choose_match_with_alternatives(source, candidates)
    return candidate, reason


def _clean_name(value: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", " ", value or "").strip()[:100].strip()


def _source_result(source: SourcePlaylist, ref: SourceRef) -> dict:
    return {
        "source": source.source,
        "source_name": source.name,
        "source_url": ref.url,
        "source_count": len(source.tracks),
        "matched": [],
        "unmatched": [],
        "warnings": list(source.warnings),
        "added_count": 0,
    }


def import_playlist(
    ref: SourceRef,
    provider: str,
    requested_name: str | None,
    tidal_auth_path: Path,
    qobuz_config_path: Path,
    progress=None,
    fetcher=fetch_source_playlist,
    destination: Destination | None = None,
    delay: float = 0.12,
    review_handler=None,
) -> dict:
    progress = progress or (lambda message: None)
    try:
        source = fetcher(ref)
    except SourceError as exc:
        raise PlaylistImportError(str(exc)) from None
    if not source.tracks:
        raise PlaylistImportError("La playlist source ne contient aucun titre exploitable")
    if len(source.tracks) > MAX_TRACKS:
        source.tracks = source.tracks[:MAX_TRACKS]
        source.warnings.append("Import limité aux 500 premiers titres.")
    result = _source_result(source, ref)
    if destination is None:
        try:
            destination = create_destination(provider, tidal_auth_path, qobuz_config_path)
        except DestinationError as exc:
            raise PlaylistImportError(str(exc), result) from None
    progress(f"{len(source.tracks)} titres lus depuis {SOURCE_NAMES[source.source]}")
    matched = []
    seen_ids = set()
    for index, track in enumerate(source.tracks, start=1):
        try:
            candidates = destination.search(track)
        except DestinationError as exc:
            result["matched_count"] = len(matched)
            result["unmatched_count"] = len(result["unmatched"])
            raise PlaylistImportError(f"Recherche {provider} interrompue : {exc}", result) from None
        candidate, reason, alternatives = choose_match_with_alternatives(track, candidates)
        if not candidate and alternatives and review_handler is not None:
            selected = review_handler(track, alternatives, reason)
            if selected is None:
                candidate, reason = None, "Ignoré par l’utilisateur"
            else:
                candidate = next((item for item in alternatives if item.id == selected.id), None)
                if candidate is None:
                    raise PlaylistImportError("Choix de correspondance invalide", result)
                reason = ""
        if candidate and candidate.id in seen_ids:
            candidate, reason = None, "Doublon ignoré"
        if not candidate and reason == "Aucune correspondance fiable":
            reason = explain_no_match(track, candidates)
        if candidate:
            seen_ids.add(candidate.id)
            matched.append((track, candidate))
            result["matched"].append({
                "title": track.title,
                "artist": track.artist,
                "destination_title": candidate.title,
                "destination_artist": candidate.artist,
            })
        else:
            result["unmatched"].append({
                "title": track.title,
                "artist": track.artist,
                "reason": reason or "Aucune correspondance fiable",
            })
        if index % 10 == 0 or index == len(source.tracks):
            progress(f"{index}/{len(source.tracks)} titres analysés")
        if delay and index < len(source.tracks):
            time.sleep(delay)
    result["matched_count"] = len(matched)
    result["unmatched_count"] = len(result["unmatched"])
    if not matched:
        raise PlaylistImportError("Aucune correspondance fiable : aucune playlist créée", result)
    playlist_name = _clean_name(requested_name or "") or _clean_name(source.name) or "Playlist importée"
    description = _clean_name(f"Import Resonance depuis {SOURCE_NAMES[source.source]} — {source.name}")[:200]
    try:
        created = destination.create_playlist(playlist_name, description)
    except DestinationError as exc:
        raise PlaylistImportError(f"Création impossible : {exc}", result) from None
    result["destination"] = {
        "provider": provider,
        "id": created.id,
        "url": created.url,
        "name": playlist_name,
    }
    progress(f"Playlist privée créée : {playlist_name}")
    try:
        for offset in range(0, len(matched), 100):
            batch = matched[offset:offset + 100]
            added = destination.add_tracks(created.id, [candidate.id for _, candidate in batch], offset)
            result["added_count"] += added
            progress(f"{min(offset + len(batch), len(matched))}/{len(matched)} titres ajoutés")
    except DestinationError as exc:
        result["error"] = str(exc)
        raise PlaylistImportError(f"Playlist créée, mais ajout interrompu : {exc}", result) from None
    if result["added_count"] < len(matched):
        result["warnings"].append(
            f"Certains titres correspondants n’ont pas pu être ajoutés ({len(matched) - result['added_count']})."
        )
    return result
