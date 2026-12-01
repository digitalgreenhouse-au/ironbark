"""crash.log and Windows exceptions that were handled (crash.tidy_handled, __main__._start_crash_log):
a run that closed normally keeps one line for them instead of pages of thread lists; a run that didn't
is left as it was; and on Windows faulthandler lists only the thread an exception is on."""
from __future__ import annotations

import sys
import threading

import pytest

from ironbark import __main__ as start
from ironbark import crash, logs, platforms, settings

STARTED = "--- Ironbark 0.55.3 started 30/11/2026 15:29:23 ---\n"
LATER = "--- Ironbark 0.55.8 started 01/12/2026 16:59:11 ---\n"
CLEAN = "--- Ironbark closed normally 01/12/2026 16:59:00 ---\n"


def every_thread(code: str = "code 0x80030070") -> str:
    """faulthandler's entry with every thread listed (as before this fix)."""
    return (f"Windows fatal exception: {code}\n\n"
            "Thread 0x0000b9a8 (most recent call first):\n"
            '  File "threading.py", line 359 in wait\n'
            '  File "ironbark\\proof.py", line 157 in _check_loop\n\n'
            "Thread 0x00014cf8 (most recent call first):\n"
            "  <no Python frame>\n\n"
            "Thread 0x0000c074 (most recent call first):\n"
            '  File "tkinter\\__init__.py", line 1505 in mainloop\n'
            '  File "launch.py", line 102 in <module>\n')


def this_thread(code: str = "code 0x80010105") -> str:
    """faulthandler's entry with only the thread it's on (on Windows from this fix): none for a thread
    Python doesn't know, or the one it's on."""
    return f"Windows fatal exception: {code}\n\n"


ERROR = ("17:01:02 error in the tab-load thread:\n"
         "Traceback (most recent call last):\n"
         '  File "ironbark\\ui.py", line 10 in work\n'
         "ValueError: boom\n")


def test_a_run_that_closed_normally_keeps_one_line_for_its_handled_exceptions():
    text = (crash.TRACKING + "\n" + STARTED + every_thread() + every_thread() + ERROR
            + this_thread() + "\n" + CLEAN + "\n" + LATER)
    tidied = crash.tidy_handled(text)
    assert "Windows fatal exception" not in tidied and "Thread 0x" not in tidied
    summary = crash.handled_line({"code 0x80030070": 2, "code 0x80010105": 1})
    assert tidied == (crash.TRACKING + "\n" + STARTED + summary + "\n" + ERROR + CLEAN + "\n" + LATER)
    assert summary.startswith("(Windows reported 3 exceptions here that were handled")
    assert "code 0x80030070 ×2, code 0x80010105 ×1" in summary
    assert crash.tidy_handled(tidied) == tidied                        # again: nothing changes
    one = crash.handled_line({"access violation": 1})
    assert "1 exception here that was handled" in one and "access violation ×1" in one


def test_a_run_that_did_not_close_normally_is_left_as_it_was():
    crashed = STARTED + every_thread() + every_thread("access violation")
    fine = LATER + every_thread() + CLEAN
    text = crashed + "\n" + fine
    tidied = crash.tidy_handled(text)
    assert tidied.startswith(crashed)                                   # (there it may be the crash itself)
    assert tidied == crashed + "\n" + LATER + crash.handled_line({"code 0x80030070": 1}) + "\n" + CLEAN


def test_what_comes_after_a_clean_exit_is_left_as_it_was():
    after = every_thread("access violation")                            # (a crash while shutting down)
    text = STARTED + every_thread() + CLEAN + after
    assert crash.tidy_handled(text) == STARTED + crash.handled_line({"code 0x80030070": 1}) + "\n" + CLEAN + after
    assert crash.closed_unexpectedly(crash.tidy_handled(text)) == crash.closed_unexpectedly(text) is True


def test_an_exception_noted_while_the_last_was_being_written_is_counted():
    cut = every_thread()[:-30] + "Windows fatal exception: access violation\n\n"
    tidied = crash.tidy_handled(STARTED + cut + CLEAN)
    assert tidied == STARTED + crash.handled_line({"code 0x80030070": 1, "access violation": 1}) + "\n" + CLEAN


def test_a_log_with_no_runs_or_none_of_these_is_unchanged():
    for text in ("", crash.TRACKING + "\n", STARTED + ERROR + CLEAN, "some older text\n" + STARTED):
        assert crash.tidy_handled(text) == text


# -- at start-up -------------------------------------------------------------------------------------
@pytest.fixture
def app(tmp_path, monkeypatch):
    folder = tmp_path / "app"
    folder.mkdir()
    monkeypatch.setattr(settings, "settings_path", lambda: folder / "settings.json")
    enabled = []
    monkeypatch.setattr(start.faulthandler, "enable", lambda **kwargs: enabled.append(kwargs))
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)   # put back afterwards
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(start, "_crash_file", None)
    yield folder, enabled
    if start._crash_file is not None:
        start._crash_file.close()
        start._crash_file = None
    logs.shutdown()


def test_the_start_tidies_crash_log_before_adding_to_it(app):
    folder, enabled = app
    log = folder / "crash.log"
    log.write_text(crash.TRACKING + "\n" + STARTED + every_thread() + CLEAN, encoding="utf-8")
    start._start_crash_log()
    start._crash_file.flush()
    text = log.read_text(encoding="utf-8")
    assert "Thread 0x" not in text and crash.handled_line({"code 0x80030070": 1}) in text
    assert text.rstrip().endswith("---") and " started " in text.splitlines()[-1]   # (this run's start, after)
    assert not crash.take_unexpected_exit()
    assert not (folder / "crash.log.tidy").exists()
    assert enabled and enabled[0]["all_threads"] is (not platforms.IS_WINDOWS)


def test_a_crash_log_that_cant_be_saved_tidied_is_left_as_it_was(app, monkeypatch):
    folder, _enabled = app
    log = folder / "crash.log"
    before = crash.TRACKING + "\n" + STARTED + every_thread() + CLEAN
    log.write_text(before, encoding="utf-8")

    def refuse(*args):
        raise PermissionError("in use")
    monkeypatch.setattr(start.os, "replace", refuse)
    start._start_crash_log()                                            # (the start carries on)
    start._crash_file.flush()
    assert log.read_text(encoding="utf-8").startswith(before)
    assert not (folder / "crash.log.tidy").exists()


def test_a_crash_noted_before_the_tidy_is_still_found(app):
    folder, _enabled = app
    (folder / "crash.log").write_text(crash.TRACKING + "\n" + STARTED + every_thread() + CLEAN + "\n" + LATER
                                      + every_thread("access violation"), encoding="utf-8")
    start._start_crash_log()
    assert crash.take_unexpected_exit()                                 # the last run crashed: said
