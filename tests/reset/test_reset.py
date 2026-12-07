"""Application reset (app/reset.py): what is deleted, what is kept, retry on a file still in use."""

import json

from app import reset


def _private(tmp_path):
    d = tmp_path / "private"
    (d / "data" / "tiles").mkdir(parents=True)
    (d / "data" / "trainingapp.db").write_text("db")
    (d / "webview").mkdir()
    (d / "demo").mkdir()
    (d / "demo" / "trainingapp.db").write_text("demo")
    (d / "backup").mkdir()
    (d / "backup" / "me.json").write_text("{}")
    (d / ".env").write_text("GARMIN_API_KEY=x")
    (d / ".gitkeep").write_text("")
    return d


def _request(d, monkeypatch, data_dir=None):
    monkeypatch.setattr(reset, "on_request", None)
    monkeypatch.setattr(reset, "requested_here", False)
    reset.request(data_dir or d / "data", d)


def test_nothing_deleted_without_a_request(tmp_path):
    """Without a pending reset, starting the application deletes nothing."""
    d = _private(tmp_path)
    assert reset.apply(d) == []
    assert (d / ".env").exists() and (d / "data").exists()


def test_reset_empties_private_but_keeps_backup_demo_and_gitkeep(tmp_path, monkeypatch):
    """A reset closes the window and empties private/, except the backup, the demo database and .gitkeep."""
    d = _private(tmp_path)
    closed = []
    monkeypatch.setattr(reset, "requested_here", False)
    monkeypatch.setattr(reset, "on_request", lambda: closed.append(True))
    reset.request(d / "data", d)
    assert closed == [True] and reset.requested_here and reset.pending(d)
    assert reset.apply(d) == []
    assert sorted(p.name for p in d.iterdir()) == [".gitkeep", "backup", "demo"]
    assert (d / "demo" / "trainingapp.db").read_text() == "demo"
    assert (d / "backup" / "me.json").exists()
    assert not reset.pending(d)


def test_data_folder_outside_private_loses_only_the_application_files(tmp_path, monkeypatch):
    """With OPENSTRIDE_DATA_DIR elsewhere, its database and caches are deleted, its other files kept."""
    d = _private(tmp_path)
    data = tmp_path / "elsewhere"
    (data / "tiles").mkdir(parents=True)
    (data / "trainingapp.db").write_text("db")
    (data / "notes.txt").write_text("mine")
    _request(d, monkeypatch, data)
    assert reset.apply(d) == []
    assert sorted(p.name for p in data.iterdir()) == ["notes.txt"]


def test_demo_data_folder_is_recognised(tmp_path):
    """The demo database (OPENSTRIDE_DATA_DIR=private/demo) is recognised: the route refuses the reset."""
    d = _private(tmp_path)
    assert reset.is_demo(d / "demo", d) and not reset.is_demo(d / "data", d)


def test_entry_in_use_stays_listed_alone_for_the_next_start(tmp_path, monkeypatch):
    """A file still in use stays listed for the next start; settings written since then are never deleted."""
    d = _private(tmp_path)
    _request(d, monkeypatch)
    real = reset._delete

    def locked(path):
        if path.name == "webview":
            raise PermissionError("in use")
        real(path)

    monkeypatch.setattr(reset, "_delete", locked)
    assert [p.name for p in reset.apply(d)] == ["webview"]
    assert not (d / ".env").exists()
    listed = json.loads((d / reset.MARKER_NAME).read_text())["paths"]
    assert [p.rsplit("\\", 1)[-1].rsplit("/", 1)[-1] for p in listed] == ["webview"]
    (d / ".env").write_text("STRAVA_CLIENT_ID=new")  # set up again before the next start
    monkeypatch.setattr(reset, "_delete", real)
    assert reset.apply(d) == [] and not reset.pending(d)
    assert (d / ".env").read_text() == "STRAVA_CLIENT_ID=new"


def test_unreadable_request_deletes_nothing(tmp_path):
    """A damaged reset.json deletes nothing and is dropped."""
    d = _private(tmp_path)
    (d / reset.MARKER_NAME).write_text("{not json")
    assert reset.apply(d) == []
    assert (d / ".env").exists() and not reset.pending(d)
