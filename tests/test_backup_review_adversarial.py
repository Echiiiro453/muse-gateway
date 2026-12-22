"""Independent adversarial restore checks using only synthetic tmp_path data.

MUSE_TEST_BACKUP_BASE=1 loads the reviewed git source in memory to reproduce
these same regressions, without checking out or changing the working tree.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import types
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[1]
BASE = "5dfed77375689835f92c9491744b710463ac3591"


@pytest.fixture
def backup_module(monkeypatch):
    script = ROOT / "scripts" / "backup_state.py"
    if os.environ.get("MUSE_TEST_BACKUP_BASE") == "1":
        result = subprocess.run(
            ["git", "show", f"{BASE}:scripts/backup_state.py"],
            cwd=ROOT, check=True, capture_output=True)
        source = result.stdout.decode("utf-8")
    else:
        source = script.read_text(encoding="utf-8")
    module = types.ModuleType("backup_independent_review")
    module.__file__ = str(script)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    exec(compile(source, str(script), "exec"), module.__dict__)
    return module


def _zip(path, files, **metadata):
    manifest = {
        "files": {
            name: {"sha256": hashlib.sha256(data).hexdigest(),
                   "size": len(data)}
            for name, data in files.items()
        },
        **metadata,
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("manifest.json", json.dumps(manifest))
    return path


def _sentinels(into):
    return {
        str(p.relative_to(into)): p.read_bytes()
        for p in into.rglob("*") if p.is_file()
    }


def test_empty_canonical_raw_database_is_not_resumable(
        tmp_path, backup_module, capsys):
    """SQLite accepts a zero-byte file; that is not a validated snapshot."""
    into = tmp_path / "destination"
    into.mkdir()
    (into / "sentinel.bin").write_bytes(b"\x00keep\xff")
    before = _sentinels(into)
    archive = _zip(
        tmp_path / "empty-db.zip", {"responses_store.db": b""},
        sqlite_snapshot={"responses_store.db": "raw"})
    assert backup_module.main([
        "--restore", str(archive), "--into", str(into), "--force"]) == 1
    output = capsys.readouterr()
    assert json.loads(output.out)["ok"] is False
    assert "Traceback" not in output.err
    assert _sentinels(into) == before
    assert not list(tmp_path.glob(".restore-staging-*"))


@pytest.mark.parametrize("name", [
    "COM\u00b9.txt", "lpt\u00b2.log", "aux.txt",
    "folder./proof.txt", "folder /proof.txt",
    "folder/proof.txt:stream", "folder\\..\\escape.txt",
])
def test_portable_aliases_refused_without_touching_sentinels(
        tmp_path, backup_module, capsys, name):
    into = tmp_path / "destination"
    into.mkdir()
    outside = tmp_path / "escape.txt"
    outside.write_bytes(b"outside-sentinel")
    (into / "sentinel.bin").write_bytes(b"inside-sentinel")
    before = _sentinels(into)
    archive = _zip(tmp_path / "alias.zip", {name: b"replacement"})
    assert backup_module.main([
        "--restore", str(archive), "--into", str(into), "--force"]) == 1
    output = capsys.readouterr()
    assert json.loads(output.out)["ok"] is False
    assert "Traceback" not in output.err
    assert outside.read_bytes() == b"outside-sentinel"
    assert _sentinels(into) == before
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_unclaimed_wal_member_is_refused_before_publication(
        tmp_path, backup_module, capsys):
    """An unlisted ZIP member must not be silently ignored by restore."""
    archive = _zip(tmp_path / "unclaimed.zip", {"cookies.txt": b"synthetic"})
    with zipfile.ZipFile(archive, "a") as writer:
        writer.writestr("responses_store.db-wal", b"unclaimed-sidecar")
    into = tmp_path / "new-destination"
    assert backup_module.main([
        "--restore", str(archive), "--into", str(into)]) == 1
    output = capsys.readouterr()
    assert json.loads(output.out)["ok"] is False
    assert not into.exists()
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_raw_zip_filename_nul_is_not_silently_truncated(
        tmp_path, backup_module, capsys):
    """ZipInfo.filename hides NUL suffixes; inspect orig_filename too."""
    archive = tmp_path / "nul-header.zip"
    data = b"synthetic"
    manifest = {"files": {"safe.txt": {
        "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}}}
    with zipfile.ZipFile(archive, "w") as writer:
        writer.writestr("safe.txtXhidden", data)
        writer.writestr("manifest.json", json.dumps(manifest))
    raw = archive.read_bytes()
    assert raw.count(b"safe.txtXhidden") == 2
    archive.write_bytes(raw.replace(b"safe.txtXhidden", b"safe.txt\x00hidden"))
    into = tmp_path / "new-destination"
    assert backup_module.main([
        "--restore", str(archive), "--into", str(into)]) == 1
    output = capsys.readouterr()
    assert json.loads(output.out)["ok"] is False
    assert not into.exists()
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_failed_publication_does_not_write_through_existing_hardlink(
        tmp_path, backup_module, monkeypatch, capsys):
    """Rollback must not rewrite a never-replaced hardlink in place."""
    outside = tmp_path / "outside-sentinel.txt"
    outside.write_bytes(b"old-b")
    os.utime(outside, ns=(1_700_000_000_000_000_000,
                          1_700_000_000_000_000_000))
    stamp = outside.stat().st_mtime_ns
    into = tmp_path / "destination"
    into.mkdir()
    (into / "a.txt").write_bytes(b"old-a")
    linked = into / "b.txt"
    try:
        os.link(outside, linked)
    except (OSError, NotImplementedError) as error:
        pytest.skip(f"filesystem does not support synthetic hardlinks: {error}")
    archive = _zip(
        tmp_path / "hardlink.zip", {"a.txt": b"new-a", "b.txt": b"new-b"})
    original_replace = backup_module.os.replace
    failed = False

    def fail_on_linked_target(source, destination):
        nonlocal failed
        if Path(destination) == linked and not failed:
            failed = True
            raise OSError("synthetic publication failure before replacing b")
        return original_replace(source, destination)

    monkeypatch.setattr(backup_module.os, "replace", fail_on_linked_target)
    assert backup_module.main([
        "--restore", str(archive), "--into", str(into), "--force"]) == 1
    output = capsys.readouterr()
    assert json.loads(output.out)["ok"] is False
    assert outside.read_bytes() == b"old-b"
    assert outside.stat().st_mtime_ns == stamp
    assert (into / "a.txt").read_bytes() == b"old-a"
    assert linked.read_bytes() == b"old-b"
    assert os.path.samefile(outside, linked)
    assert not list(tmp_path.glob(".restore-staging-*"))
    assert not list(tmp_path.glob(".restore-journal-*"))


def test_rollback_preserves_original_timestamp_and_ntfs_streams(
        tmp_path, backup_module, monkeypatch, capsys):
    into = tmp_path / "destination"
    into.mkdir()
    first = into / "a.txt"
    first.write_bytes(b"original-a")
    (into / "b.txt").write_bytes(b"original-b")
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        Path(str(first) + ":synthetic-stream").write_bytes(b"original-ads")
        set_attrs = ctypes.WinDLL("kernel32", use_last_error=True).SetFileAttributesW
        set_attrs.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
        set_attrs.restype = wintypes.BOOL
        assert set_attrs(str(first), 0x2), ctypes.get_last_error()  # HIDDEN
    os.utime(first, ns=(946_684_800_000_000_000, 946_684_800_000_000_000))
    timestamp = first.stat().st_mtime_ns
    archive = _zip(
        tmp_path / "metadata.zip", {"a.txt": b"new-a", "b.txt": b"new-b"})
    original_replace = backup_module.os.replace
    failed = False

    def fail_second_once(source, destination):
        nonlocal failed
        if Path(destination) == into / "b.txt" and not failed:
            failed = True
            raise OSError("synthetic second publication failure")
        return original_replace(source, destination)

    monkeypatch.setattr(backup_module.os, "replace", fail_second_once)
    assert backup_module.main([
        "--restore", str(archive), "--into", str(into), "--force"]) == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False
    assert first.read_bytes() == b"original-a"
    assert first.stat().st_mtime_ns == timestamp
    assert (into / "b.txt").read_bytes() == b"original-b"
    if os.name == "nt":
        assert Path(str(first) + ":synthetic-stream").read_bytes() == b"original-ads"
        assert first.stat().st_file_attributes & 0x2


@pytest.mark.skipif(os.name != "nt", reason="Windows short-path alias contract")
def test_external_short_alias_cannot_overwrite_main_publication(
        tmp_path, backup_module, capsys):
    if os.environ.get("MUSE_TEST_BACKUP_BASE") == "1":
        pytest.skip("explicit external mapping CLI was introduced after the base")
    import ctypes
    from ctypes import wintypes
    into = tmp_path / "long-destination-for-alias"
    into.mkdir()
    (into / "victim.txt").write_bytes(b"original")
    get_short = ctypes.WinDLL("kernel32", use_last_error=True).GetShortPathNameW
    get_short.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    get_short.restype = wintypes.DWORD
    buffer = ctypes.create_unicode_buffer(32768)
    length = get_short(str(into), buffer, len(buffer))
    assert 0 < length < len(buffer), ctypes.get_last_error()
    alias = Path(buffer.value)
    if str(alias).casefold() == str(into).casefold():
        pytest.skip("volume does not provide a distinct 8.3 alias")
    archive = _zip(
        tmp_path / "short-alias.zip",
        {"victim.txt": b"main-data", "ext.txt": b"external-data"},
        externos=[{"arquivo": "ext.txt", "origem": "historical-only",
                   "papel": "extra_file", "modo": "raw"}])
    before = _sentinels(into)
    assert backup_module.main([
        "--restore", str(archive), "--into", str(into), "--force",
        "--restaurar-externo", f"ext.txt={alias / 'victim.txt'}",
        "--sobrescrever-externos"]) == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False
    assert _sentinels(into) == before
    assert not list(tmp_path.glob(".restore-staging-*"))
