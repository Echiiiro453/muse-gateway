"""Somente estados artificiais; nenhum processo do gateway ativo é acessado."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import socket
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import estado_externo as ext
import muse_facil


def snapshot(folder):
    return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).digest()
            for p in folder.rglob("*") if p.is_file()}


@pytest.fixture
def instance(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("MUSE_"):
            monkeypatch.delenv(name)
    project = tmp_path / "Código teste"
    project.mkdir()
    parent = tmp_path / "Instância privada"
    parent.mkdir(mode=0o700)
    if os.name == "nt":
        # A pasta é exclusiva deste teste. Remover só a herança não elimina
        # entradas explícitas que o runner possa ter colocado nela.
        provision = """
        $ErrorActionPreference = 'Stop'
        $userSid = [Security.Principal.WindowsIdentity]::GetCurrent().User
        $acl = New-Object Security.AccessControl.DirectorySecurity
        $acl.SetOwner($userSid)
        $acl.SetAccessRuleProtection($true, $false)
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            $userSid, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        $acl.AddAccessRule($rule)
        [IO.Directory]::SetAccessControl($env:TEST_INSTANCE_DIR, $acl)
        """
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                        "-Command", provision], check=True,
                       env=dict(os.environ, TEST_INSTANCE_DIR=str(parent)))
    monkeypatch.setattr(ext, "ROOT", project)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        monkeypatch.setenv("PORT", str(sock.getsockname()[1]))
    (project / ext.KEY).write_text("synthetic-secret-key")
    (project / ext.COOKIE).write_text("synthetic-secret-cookie")
    (project / "sessions.json").write_text('{"a":{"sid":"synthetic-session"}}')
    (project / "gateway-tasks.json").write_text('{"version":1,"tasks":{}}')
    (project / "source.py").write_text("# original\n")
    with closing(sqlite3.connect(project / ext.DB)) as db:
        db.execute("CREATE TABLE responses(seq INTEGER PRIMARY KEY,response_id TEXT,ts REAL,size INTEGER,payload TEXT)")
    return project, parent / "state"


def test_preview_and_wal(instance, capsys):
    src, dest = instance
    with closing(sqlite3.connect(src / ext.DB)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("INSERT INTO responses VALUES(1,'id',0,2,'[]')")
        db.commit()
        assert Path(str(src / ext.DB) + "-wal").stat().st_size > 0
        before = snapshot(src)
        ext.prepare(dest)
        assert not dest.exists() and snapshot(src) == before
        ext.prepare(dest, True)
    assert not (dest / "source.py").exists()
    with closing(sqlite3.connect(dest / ext.DB)) as out:
        assert out.execute("SELECT payload FROM responses").fetchone() == ("[]",)
        assert out.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    output = capsys.readouterr()
    assert all(s not in output.out + output.err for s in ("synthetic", "secret"))


def test_restart_and_inventory(instance, monkeypatch):
    src, dest = instance
    assert muse_facil.settings(src)[0] == src
    original = snapshot(src)
    ext.prepare(dest, True)
    env = ext.environment(dest)
    with monkeypatch.context() as m:
        for name in ("MUSE_STATE_DIR", "MUSE_COOKIES"):
            m.setenv(name, env[name])
        assert muse_facil.settings(src)[:2] == (dest, dest / ext.COOKIE)
    setup = """
from pathlib import Path
import sys
sys.path.insert(0,sys.argv[1])
import server
from muse.response_store import ResponseStore
dest=Path(sys.argv[2])
assert server.API_KEY_FILE == dest/'gateway-api-key.txt'
assert server.API_KEY_FILE.read_text() == 'synthetic-secret-key'
assert server.SESSIONS_FILE.parent == dest
store=ResponseStore()
"""
    first = """
orig=server.os.replace
def checked(a,b):
    assert a.parent == b.parent == dest and a.suffix == '.tmp'
    return orig(a,b)
server.os.replace=checked
server.state['sessions']=server._load_sessions()
server.state['sessions']['b']={'sid':'new'}
server._save_sessions()
assert store.put('id',[{'role':'user','content':'x'}])
"""
    second = """
assert store.get('id') == [{'role':'user','content':'x'}]
server.state['sessions']=server._load_sessions()
assert server.state['sessions'].pop('b')['sid']=='new'
server._save_sessions()
"""
    for code in (first, second):
        subprocess.run([sys.executable, "-B", "-c", setup + code, str(ROOT), str(dest)],
                       env=env, cwd=src, check=True, capture_output=True)
        assert snapshot(src) == original
    (src / "source.py").write_text("# edited\n")
    assert snapshot(src) != original
    with pytest.raises(ValueError):
        ext.prepare(dest, True)
    assert muse_facil.settings(src)[0] == src
    assert json.loads((src / "sessions.json").read_bytes()) == {"a":{"sid":"synthetic-session"}}


def test_external_paths_and_instances(instance, monkeypatch):
    src, dest = instance
    for name, file in (("MUSE_COOKIES",ext.COOKIE), ("MUSE_RESPONSES_DB",ext.DB)):
        external = src.parent / file
        (src / file).rename(external)
        monkeypatch.setenv(name, str(external))
    cache = src.parent / "cache"
    cache.mkdir()
    monkeypatch.setenv("MUSE_MEDIA_CACHE_DIR", str(cache))
    ext.prepare(dest, True)
    env = ext.environment(dest)
    assert env["MUSE_MEDIA_CACHE_DIR"] == str(cache)
    for name in ("MUSE_COOKIES","MUSE_RESPONSES_DB"):
        assert env[name] == os.environ[name]
    monkeypatch.setattr(ext, "ROOT", src.parent / "other")
    with pytest.raises(ValueError, match="outra instalação"):
        ext.environment(dest)


def test_backup_restore_wal_and_privacy(instance, capsys):
    src, dest = instance
    ext.prepare(dest, True)
    archives = dest.parent / "backups"
    assert ext.backup.cmd_backup(dest, archives, "teste") == 0
    archive = next(archives.glob("*.zip"))
    restored = dest.parent / "restaurado"
    assert ext.backup.cmd_restore(archive, restored, False) == 0
    assert (restored / ext.KEY).read_bytes() == (src / ext.KEY).read_bytes()
    with closing(sqlite3.connect(restored / ext.DB)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    output = capsys.readouterr()
    assert "synthetic-secret" not in output.out + output.err


def test_two_roots_choose_independent_states(instance, monkeypatch):
    src, first = instance
    ext.prepare(first, True)
    second_project = src.parent / "Outro projeto"
    ext.shutil.copytree(src, second_project)
    (second_project / ext.KEY).write_text("other-synthetic")
    monkeypatch.setattr(ext, "ROOT", second_project)
    second = first.with_name("outro")
    ext.prepare(second, True)
    assert Path(ext.environment(second)["MUSE_STATE_DIR"]) == second
    assert (first / ext.KEY).read_bytes() != (second / ext.KEY).read_bytes()
    with pytest.raises(ValueError):
        ext.environment(first)


def test_refuses_live_port(instance, monkeypatch):
    src, dest = instance
    before = snapshot(src)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        monkeypatch.setenv("PORT", str(listener.getsockname()[1]))
        with pytest.raises(ext.Refusal, match="porta ocupada"):
            ext.prepare(dest, True)
    assert not dest.exists() and snapshot(src) == before


def test_runtime_lost_files_do_not_initialize_empty(instance, monkeypatch):
    import server
    src, dest = instance
    ext.prepare(dest, True)
    monkeypatch.setenv("MUSE_EXTERNAL_INSTANCE", "1")
    monkeypatch.setenv("MUSE_STATE_DIR", str(dest))
    monkeypatch.setenv("MUSE_MEDIA_CACHE_DIR", str(dest / "media"))
    monkeypatch.setattr(server, "API_KEY_FILE", dest / ext.KEY)
    monkeypatch.setattr(server, "SESSIONS_FILE", dest / "sessions.json")
    monkeypatch.setattr(server, "MEDIA_MAP_FILE", dest / "media_map.json")
    monkeypatch.setattr(server, "state", {})
    monkeypatch.setattr(sys, "argv", ["server.py"])
    (dest / "sessions.json").unlink()
    (dest / ext.KEY).unlink()
    with pytest.raises(FileNotFoundError):
        server._load_sessions()
    with pytest.raises(RuntimeError, match="Chave da instância"):
        server.main()
    assert not (dest / ext.KEY).exists() and not (dest / "sessions.json").exists()


@pytest.mark.parametrize("failure", ["json", "occupied", "inside", "copy", "denied", "lost_key"])
def test_refusals(instance, monkeypatch, failure):
    src, dest = instance
    if failure == "occupied":
        dest.mkdir()
    if failure == "json":
        (src / "sessions.json").write_text("invalid")
    if failure == "inside":
        dest = src / "other"
    if failure == "copy":
        original = ext.shutil.copyfile
        def interrupt(source, target):
            original(source, target)
            raise InterruptedError
        monkeypatch.setattr(ext.shutil, "copyfile", interrupt)
    if failure == "denied":
        def fail(*args):
            raise PermissionError
        monkeypatch.setattr(ext.shutil, "copyfile", fail)
    before = snapshot(src)
    if failure == "lost_key":
        ext.prepare(dest, True)
        (dest / ext.KEY).unlink()
        with pytest.raises(ValueError):
            ext.environment(dest)
    else:
        with pytest.raises((ValueError, OSError)):
            ext.prepare(dest, True)
    assert snapshot(src) == before
    assert not (dest / ext.KEY).exists()
    assert not list(dest.parent.glob(".muse-*"))
