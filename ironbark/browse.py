"""The Library's browse views, no UI: albums made from indexed tracks, grouped by artist, genre,
year or composer, or listed newest first; and the sort order for each column.

- **Album artist vs track artist**: an album is listed under its album-artist tag. Without one,
  under the artist when every track has the same one; a compilation (tagged as one, or tracks by
  several artists with no album artist) goes under **Various Artists**.
- **A folder of singles** (songs from many albums in one folder): a folder of music is listed as
  one album, but its songs only count as one album when one album tag is on more than half of the
  tagged ones (`shared_album`). A folder whose songs don't share one is listed under its own
  name, by Various Artists — or by the one artist when every song is theirs — and with a year only
  when most of its songs share it. It never borrows the album, artist or year of whichever single
  happens to be most common in it.
- **Genres / composers**: a tag can hold several ("Rock; Pop"); the album is listed under each.
- **Sorting**: names sort the way people expect — "The Beatles" under B, "2" before "10".
"""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from . import searchfold
from .library import Album, Track, album_folder_text, natural_key, play_order, sort_name

VARIOUS = "Various Artists"
UNKNOWN = {"artist": "Unknown artist", "genre": "No genre", "year": "Unknown year", "composer": "No composer"}

VIEWS = ("albums", "artists", "genres", "years", "composers", "recent")
VIEW_TITLES = {"albums": "Albums", "artists": "Artists", "genres": "Genres", "years": "Years",
               "composers": "Composers", "recent": "Recently added"}
COLUMNS = ("album", "artist", "year", "quality", "tracks", "added")
# The sort each view starts with: (column, newest/biggest first?)
DEFAULT_SORT = {"recent": ("added", True)}
# The album rules' version (make_album): bump it when they change, and the library database makes
# every album's row again in the background (library_db.LibraryDB.regroup).
ALBUM_RULES = 2   # 2: a folder of singles is listed under its own name (shared_album)


def split_values(text: str) -> list[str]:
    """ "Rock; Pop" -> ["Rock", "Pop"] (the index joins several values of a tag with "; ")."""
    return [part.strip() for part in (text or "").split(";") if part.strip()]


def _shared(values):
    """The value on more than half of the non-empty `values` (None when none is)."""
    counted = Counter(v for v in values if v)
    if counted:
        value, count = counted.most_common(1)[0]
        if count * 2 > counted.total():
            return value
    return None


def shared_album(tracks) -> str | None:
    """The album tag a folder's songs share: the one on more than half of the songs that have an
    album tag ("" when none has one). None when they don't share one — a folder of singles, songs
    from many albums (see the module notes)."""
    albums = [t.album for t in tracks if t.album]
    return _shared(albums) if albums else ""


def singles_artist(tracks) -> str:
    """Who a folder of singles is by: the one artist when every song is theirs (album artist, else
    artist; case and spaces ignored), else Various Artists ("" when none is tagged)."""
    names: dict[str, str] = {}
    for track in tracks:
        who = (track.album_artist or track.artist).strip()
        if who:
            names.setdefault(who.casefold(), who)
    if len(names) > 1:
        return VARIOUS
    return next(iter(names.values()), "")


def album_artist(tracks: list[Track]) -> str:
    """Who an album is by (see the module notes)."""
    tagged = Counter(t.album_artist for t in tracks if t.album_artist)
    if tagged:
        return tagged.most_common(1)[0][0]
    artists: dict[str, str] = {}
    for track in tracks:
        if track.artist.strip():
            artists.setdefault(track.artist.strip().casefold(), track.artist.strip())
    if any(t.compilation for t in tracks) or len(artists) > 1:
        return VARIOUS
    return next(iter(artists.values()), "")


def _most_common(values) -> object:
    counted = Counter(v for v in values if v)
    return counted.most_common(1)[0][0] if counted else None


def _distinct(texts) -> tuple[str, ...]:
    seen: dict[str, str] = {}
    for text in texts:
        for value in split_values(text):
            seen.setdefault(value.casefold(), value)
    return tuple(sorted(seen.values(), key=sort_name))


def make_album(folder: Path, tracks: list[Track], added: float = 0.0) -> Album:
    """One Album (an album folder's tracks, already in play order) with its browse details. A folder
    of singles (shared_album None) has no title, singles_artist's artist, and a year only when most
    of its songs share one."""
    first = next((t for t in tracks if t.sample_rate), tracks[0] if tracks else None)
    codecs = tuple(sorted({t.codec for t in tracks}))
    title = shared_album(tracks)
    one_album = title is not None
    return Album(path=folder, name=folder.name, track_count=len(tracks),
                 sample_rate=first.sample_rate if first else 0, bits=first.bits if first else 0, codecs=codecs,
                 artist=album_artist(tracks) if one_album else singles_artist(tracks),
                 year=(_most_common if one_album else _shared)(t.year for t in tracks),
                 genres=_distinct(t.genre for t in tracks), composers=_distinct(t.composer for t in tracks),
                 added=added, title=title or "")


def albums_from(tracks: list[Track], added: Mapping[Path | str, float] | None = None,
                root: Path | None = None) -> list[Album]:
    """Albums from a flat list of tracks: a folder of music is an album, "CD1" / "Disc 2" folders
    count towards their parent (as library.find_albums). `added`: when each real file arrived
    (keyed by its path, or the path as text). Worked out on path text, one Path per album: making
    a Path per track was most of the time this took for a big library."""
    when_of = {os.fspath(k): v for k, v in (added or {}).items()}
    by_folder: dict[str, list[Track]] = {}
    newest: dict[str, float] = {}
    for track in tracks:
        name = os.fspath(track.path)   # (a CUE track's text is its whole file's path)
        folder = album_folder_text(os.path.dirname(name))
        by_folder.setdefault(folder, []).append(track)
        when = when_of.get(name, 0.0)
        newest[folder] = max(newest[folder], when) if folder in newest else when
    albums = []
    for text, group in by_folder.items():
        folder = Path(text)
        albums.append(make_album(folder, play_order(folder, group), newest[text]))
    names = Counter(a.name for a in albums)  # same folder name in two places: say where each lives
    for album in albums:
        if names[album.name] > 1 and album.path != root:
            album.name = f"{album.name}  ({album.path.parent.name})"
    return sorted(albums, key=lambda a: natural_key(a.name))


def quality_rank(album: Album) -> tuple:
    """Quality column order: lossy first, then by bit depth and sample rate, "mixed" last."""
    if len(album.codecs) > 1:
        return (3, 0, 0)
    if album.codecs and album.quality == album.codecs[0]:  # a lossy codec
        return (0, 0, 0)
    return (1 if album.sample_rate else 2, album.bits, album.sample_rate)


def album_label(album: Album) -> str:
    """How an album is named in lists: its album tag, the folder's name only when it isn't tagged."""
    return album.title or album.name


def _name_key(album: Album) -> tuple:
    return sort_name(album_label(album)), sort_name(album.name)


def sort_key(column: str):
    """Key function for sorting albums by a column (blanks / unknowns go last when ascending). The
    album column sorts by the name shown (album_label)."""
    if column == "artist":
        return lambda a: (not a.artist, sort_name(a.artist), _name_key(a))
    if column == "year":
        return lambda a: (a.year is None, a.year or 0, _name_key(a))
    if column == "quality":
        return lambda a: (quality_rank(a), _name_key(a))
    if column == "tracks":
        return lambda a: (a.track_count, _name_key(a))
    if column == "added":
        return lambda a: (a.added, _name_key(a))
    return _name_key


def sort_albums(albums: list[Album], column: str = "album", reverse: bool = False) -> list[Album]:
    return sorted(albums, key=sort_key(column), reverse=reverse)


@dataclass
class Group:
    name: str                 # "Pink Floyd", "Rock", "1997", "Various Artists", "Unknown year"…
    albums: list[Album]
    unknown: bool = False     # the catch-all group for albums without that tag (listed last)


def _grouped(albums: list[Album], keys_of, unknown: str) -> list[Group]:
    groups: dict[str, Group] = {}
    for album in albums:
        keys = keys_of(album)
        for key in keys or [None]:
            label = unknown if key is None else str(key)
            fold = label.casefold() if key is not None else "\x00unknown"
            if fold not in groups:
                groups[fold] = Group(label, [], unknown=key is None)
            groups[fold].albums.append(album)
    return list(groups.values())


def group_albums(albums: list[Album], view: str) -> list[Group]:
    """The groups a browse view shows, in order: artists / genres / composers A–Z ("The" ignored;
    Various Artists after the named artists), years newest first; albums without the tag last.
    "albums" and "recent" are one flat group."""
    if view == "artists":
        groups = _grouped(albums, lambda a: [a.artist] if a.artist else [], UNKNOWN["artist"])
        order = lambda g: (g.unknown, g.name == VARIOUS, sort_name(g.name))  # noqa: E731
    elif view == "genres":
        groups = _grouped(albums, lambda a: list(a.genres), UNKNOWN["genre"])
        order = lambda g: (g.unknown, sort_name(g.name))  # noqa: E731
    elif view == "composers":
        groups = _grouped(albums, lambda a: list(a.composers), UNKNOWN["composer"])
        order = lambda g: (g.unknown, sort_name(g.name))  # noqa: E731
    elif view == "years":
        groups = _grouped(albums, lambda a: [a.year] if a.year else [], UNKNOWN["year"])
        order = lambda g: (g.unknown, -int(g.name) if not g.unknown else 0)  # noqa: E731
    else:
        return [Group("", list(albums))]
    return sorted(groups, key=order)


def matches(album: Album, words: list[str], fold=searchfold.fold) -> bool:
    """Library search: every word typed (folded: searchfold.words) appears in the album's name,
    title, artist, year, genres or composers. `fold` may be a remembering version of
    searchfold.fold."""
    haystack = fold(" ".join([album.name, album.title, album.artist, str(album.year or ""),
                              *album.genres, *album.composers]))
    return all(word in haystack for word in words)
