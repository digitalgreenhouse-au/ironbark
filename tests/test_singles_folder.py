"""A folder of singles — songs from many albums in one folder (browse.shared_album): listed under
the folder's own name, by Various Artists (or the one artist), never as the album, artist or year
of whichever single is most common in it; the same in the song list's album header and the tab's
name; and a library database made by the older album rules has its album rows made again."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from ironbark import browse, library_db
from ironbark.library import Track
from ironbark.library_db import LibraryDB
from ironbark.playlist_view import album_heading
from ironbark.ui import Tab

ROOT = Path("C:/Music") if os.name == "nt" else Path("/music")
SINGLES = ROOT / "SINGLES"


def single(name: str, album: str, artist: str, album_artist: str = "", year: str = "", n: int | None = None,
           folder: Path = SINGLES) -> Track:
    return Track(path=folder / f"{artist} - {name}.flac", title=name, artist=artist, album=album,
                 album_artist=album_artist, date=year, track_no=n, codec="FLAC", sample_rate=44100, bits=16)


def singles() -> list[Track]:
    """A folder of singles: the most common album tag is on 3 of 7 songs, the most common
    album artist on 2, the most common year on 3."""
    return [single("Little Talks", "My Head Is an Animal", "Of Monsters and Men", year="2011"),
            single("Dirty Paws", "My Head Is an Animal", "Of Monsters and Men", year="2011"),
            single("Yellow Light", "My Head Is an Animal", "Of Monsters and Men", year="2011"),
            single("Poolside", "Pool Party", "Tobias Bergson", "Tobias Bergson", "2020", 3),
            single("Waves", "Waves", "Tobias Bergson", "Tobias Bergson", "2020", 1),
            single("Water", "Water", "Tyla", "Tyla", "2023", 1),
            single("Born to Be Alive", "Born to Be Alive", "Amyl and the Sniffers", year="2026")]


# -- the rule ----------------------------------------------------------------------------------------
def test_songs_share_an_album_when_most_of_the_tagged_ones_carry_it():
    album = [single(f"Song {n}", "21", "Adele", n=n, folder=ROOT / "Adele - 21") for n in range(1, 6)]
    assert browse.shared_album(album) == "21"
    bonus = album + [single("Bonus", "21 (Deluxe)", "Adele", folder=ROOT / "Adele - 21")]
    assert browse.shared_album(bonus) == "21"                               # one odd song: still the album
    untagged = [Track(path=ROOT / "X" / "01.flac", title="x")]
    assert browse.shared_album(untagged) == ""                             # no tags: no album, not singles
    assert browse.shared_album(untagged + [album[0]]) == "21"              # the untagged ones don't count
    assert browse.shared_album(singles()) is None                          # 3 of 7: a folder of singles
    assert browse.shared_album(singles()[:2] + singles()[4:6]) is None     # 2 of 4 is not more than half


def test_a_folder_of_singles_is_listed_under_its_own_name_by_various_artists():
    [album] = browse.albums_from(singles(), {}, ROOT)
    assert album.path == SINGLES and album.track_count == 7
    assert album.title == "" and browse.album_label(album) == "SINGLES"     # not "My Head Is an Animal"
    assert album.artist == browse.VARIOUS                                   # not "Tobias Bergson"
    assert album.year is None                                               # not 2011
    groups = browse.group_albums([album], "artists")
    assert [(g.name, [a.name for a in g.albums]) for g in groups] == [("Various Artists", ["SINGLES"])]
    assert [g.name for g in browse.group_albums([album], "years")] == ["Unknown year"]


def test_one_artists_singles_are_theirs_and_keep_a_year_most_of_them_share():
    folder = ROOT / "Tobias Bergson - Singles"
    tracks = [single("Sunset", "Sunset", "Tobias Bergson", year="2020", folder=folder),
              single("Waves", "Waves", "tobias bergson ", year="2020", folder=folder),
              single("Voices", "Voices", "Tobias Bergson", year="2021", folder=folder)]
    [album] = browse.albums_from(tracks, {}, ROOT)
    assert (browse.album_label(album), album.artist, album.year) == ("Tobias Bergson - Singles", "Tobias Bergson", 2020)


def test_real_albums_are_listed_as_before():
    folder = ROOT / "Adele - 21"
    album = [single(f"Song {n}", "21", "Adele", year="2011", n=n, folder=folder) for n in range(1, 4)]
    album.append(single("Bonus", "21 (Deluxe)", "Adele", year="2012", n=4, folder=folder))
    [made] = browse.albums_from(album, {}, ROOT)
    assert (made.title, made.artist, made.year) == ("21", "Adele", 2011)
    hits = [single("A", "Hits", "Alpha", folder=ROOT / "Hits"), single("B", "Hits", "Beta", folder=ROOT / "Hits")]
    [compilation] = browse.albums_from(hits, {}, ROOT)
    assert (compilation.title, compilation.artist) == ("Hits", browse.VARIOUS)


# -- the song list's header and the tab ----------------------------------------------------------------
def test_the_song_lists_header_names_the_folder_of_singles():
    assert album_heading(singles(), SINGLES) == "SINGLES"
    folder = ROOT / "Tyla - Singles"
    one_artist = [single("Water", "Water", "Tyla", "Tyla", folder=folder),
                  single("Truth or Dare", "Truth or Dare", "Tyla", "Tyla", folder=folder)]
    assert album_heading(one_artist, folder) == "Tyla - Singles  ·  Tyla"
    assert album_heading(singles()[:1], SINGLES) == "My Head Is an Animal  ·  Of Monsters and Men"  # (only one read yet)


def test_an_album_tab_of_singles_is_named_after_its_folder():
    tab = Tab(kind="album", path=str(SINGLES), album_name="Born to Be Alive", tracks=singles())
    assert tab.title == "SINGLES"
    adele = [single(f"Song {n}", "21", "Adele", n=n, folder=ROOT / "Adele - 21") for n in range(1, 4)]
    tab = Tab(kind="album", path=str(ROOT / "Adele - 21"), album_name="21", tracks=adele + singles())
    assert tab.title == "21"                       # songs added from elsewhere don't make it a folder of singles
    assert Tab(kind="album", path=str(SINGLES), album_name="Born to Be Alive").title == "Born to Be Alive"  # (not read yet)


# -- the library database ------------------------------------------------------------------------------
@pytest.fixture
def db(tmp_path):
    database = LibraryDB.open(tmp_path / "library.db", [ROOT])
    yield database
    database.close()


def store(db: LibraryDB, folder: Path, tracks: list[Track]) -> None:
    listing = {t.path.name: (1000 + i, 5_000 + i, 1.0e9) for i, t in enumerate(tracks)}
    db.apply(library_db.folder_result(ROOT, folder, listing, {t.path.name: [t] for t in tracks}))


def test_a_new_database_is_made_by_todays_album_rules(db):
    store(db, SINGLES, singles())
    assert not db.needs_regroup
    [album] = db.albums()
    assert (album.title, album.artist, album.year) == ("", browse.VARIOUS, None)


def test_album_rows_made_by_older_rules_are_made_again(db):
    store(db, SINGLES, singles())
    adele = [single(f"Song {n}", "21", "Adele", year="2011", n=n, folder=ROOT / "Adele - 21") for n in range(1, 4)]
    store(db, ROOT / "Adele - 21", adele)
    want = db.albums()
    with db._writing():   # (as an older version stored them: the singles under one of their albums)
        db._con().execute("UPDATE albums SET title = 'My Head Is an Animal', artist = 'Tobias Bergson', year = 2011"
                          " WHERE name = 'SINGLES'")
        db._con().execute("DELETE FROM meta WHERE key = 'album_rules'")
    assert db.needs_regroup and db.albums() != want
    before = db.generation
    assert not db.regroup(batch=1, cancel=lambda: True)      # stopped after one batch: still to do
    assert db.needs_regroup and db.generation == before + 1
    assert db.regroup(batch=1)
    assert not db.needs_regroup and db.albums() == want and db.generation == before + 2
    LibraryDB.close(db)
    with LibraryDB.open(db.path, [ROOT]) as again:            # (an existing file isn't marked done unread)
        assert not again.needs_regroup


def test_a_file_from_before_the_album_rules_were_noted_is_regrouped(tmp_path):
    path = tmp_path / "library.db"
    with LibraryDB.open(path, [ROOT]) as db:
        store(db, SINGLES, singles())
        with db._writing():
            db._con().execute("DELETE FROM meta WHERE key = 'album_rules'")
    with LibraryDB.open(path, [ROOT]) as db:
        assert db.needs_regroup
