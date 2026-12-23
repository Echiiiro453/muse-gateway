"""Regressoes A01/A02/A03/A07 de scripts/backup_state.py (tmp_path apenas)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import sys
import types
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "backup_state.py"


@pytest.fixture
def mod(monkeypatch):
    source = SCRIPT.read_text(encoding="utf-8")
    module = types.ModuleType("backup_security_under_test")
    module.__file__ = str(SCRIPT)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    exec(compile(source, str(SCRIPT), "exec"), module.__dict__)
    return module


def _json(capsys):
    saida = capsys.readouterr()
    assert saida.err == ""
    return json.loads(saida.out.strip().splitlines()[-1])


def _entrada(data: bytes):
    return {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def _manifest(files, **metadata):
    return {"files": {nome: _entrada(data) for nome, data in files.items()},
            **metadata}


def _zip(path: Path, files: dict[str, bytes], *,
         manifest_text: str | None = None, **metadata) -> Path:
    manifest = _manifest(files, **metadata)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for nome, data in files.items():
            zf.writestr(nome, data)
        zf.writestr("manifest.json",
                    manifest_text if manifest_text is not None
                    else json.dumps(manifest))
    return path


def _snapshot_tree(raiz: Path) -> dict[str, bytes]:
    return {p.relative_to(raiz).as_posix(): p.read_bytes()
            for p in raiz.rglob("*") if p.is_file()}


def _mvk_db(path: Path, valor: str = "dado") -> None:
    con = sqlite3.connect(str(path))
    try:
        con.execute("CREATE TABLE t (v TEXT)")
        con.execute("INSERT INTO t VALUES (?)", (valor,))
        con.commit()
    finally:
        con.close()


def _estado_minimo(tmp_path: Path) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    state = tmp_path / "estado"
    state.mkdir()
    (state / "gateway-tasks.json").write_text("{}", encoding="utf-8")
    (state / "sessions.json").write_text("{}", encoding="utf-8")
    return state


def _patch_zip_members(path: Path, fn) -> None:
    """Aplica fn(local_bytes_dict) preservando tamanhos/CRC/checksums."""
    dados = bytearray(path.read_bytes())
    pos = 0
    while pos + 30 <= len(dados) and dados[pos:pos + 4] == b"PK\x03\x04":
        metodo = int.from_bytes(dados[pos + 8:pos + 10], "little")
        comp = int.from_bytes(dados[pos + 18:pos + 22], "little")
        nlen = int.from_bytes(dados[pos + 26:pos + 28], "little")
        elen = int.from_bytes(dados[pos + 28:pos + 30], "little")
        nome = bytes(dados[pos + 30:pos + 30 + nlen]).decode("utf-8")
        fn(dados, pos, "local", nome, 8, 6)
        pos += 30 + nlen + elen + comp
    pos = dados.find(b"PK\x01\x02")
    while pos >= 0 and dados[pos:pos + 4] == b"PK\x01\x02":
        nlen = int.from_bytes(dados[pos + 28:pos + 30], "little")
        elen = int.from_bytes(dados[pos + 30:pos + 32], "little")
        clen = int.from_bytes(dados[pos + 32:pos + 34], "little")
        nome = bytes(dados[pos + 46:pos + 46 + nlen]).decode("utf-8")
        fn(dados, pos, "central", nome, 10, 8)
        pos += 46 + nlen + elen + clen
        if dados[pos:pos + 4] != b"PK\x01\x02":
            break
    path.write_bytes(dados)


@pytest.mark.parametrize("nome", [
    "../escape.txt", "sub/../../escape.txt", "..\\escape.txt",
    "/abs.txt", "C:/Windows/evil.txt", "C:relativo.txt",
    "\\\\server\\share\\evil.txt", "\\\\?\\C:\\evil.txt",
    "folder/CON.txt", "folder/con .txt", "folder/COM1.txt",
    "folder/LPT9.log", "folder/COM\u00b9.txt", "folder/LPT\u00b2.log",
    "folder/aux.txt", "folder/nul", "folder/proof.txt:stream",
    "folder/dot./proof.txt", "folder/espaco /proof.txt",
    "folder/controle\x01.txt", "folder/<inv>.txt", "folder/pipe|.txt",
    "manifest.json/evil.txt",
])
def test_a01_recusa_caminhos_perigosos_sem_tocar_sentinelas(
        tmp_path, mod, capsys, nome):
    into = tmp_path / "destino"
    into.mkdir()
    (into / "sentinel.bin").write_bytes(b"sentinel")
    antes = _snapshot_tree(into)
    fora = tmp_path / "escape.txt"
    fora.write_bytes(b"fora")
    archive = _zip(tmp_path / "bad.zip", {nome: b"mal"})
    assert mod.main(["--restore", str(archive), "--into", str(into),
                     "--force"]) == 1
    payload = _json(capsys)
    assert payload["ok"] is False
    assert _snapshot_tree(into) == antes
    assert fora.read_bytes() == b"fora"
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_a01_zip_duplicado_colisao_casefold_e_conflito_arvore(
        tmp_path, mod, capsys):
    into = tmp_path / "destino"
    dados = b"x"
    arquivo = _zip(tmp_path / "dup.zip", {"a.txt": dados})
    # duplica entrada fisica com mesmo nome e manifest com 1 registro
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(arquivo, "a") as zf:
            zf.writestr("a.txt", dados)
    assert mod.main(["--restore", str(arquivo), "--into", str(into)]) == 1
    assert _json(capsys)["ok"] is False
    assert not into.exists()

    # colisao casefold: manifest tem os dois, ZIP tambem
    col = tmp_path / "case.zip"
    with zipfile.ZipFile(col, "w") as zf:
        zf.writestr("Outro.db", b"1")
        zf.writestr("outro.db", b"2")
        zf.writestr("manifest.json", json.dumps(_manifest(
            {"Outro.db": b"1", "outro.db": b"2"})))
    assert mod.main(["--restore", str(col), "--into", str(into)]) == 1
    assert _json(capsys)["ok"] is False
    assert not into.exists()

    # conflito arquivo/diretorio: 'dir' e 'dir/filho'
    arv = _zip(tmp_path / "tree.zip", {"dir": b"a", "dir/filho": b"b"})
    assert mod.main(["--restore", str(arv), "--into", str(into)]) == 1
    assert _json(capsys)["ok"] is False
    assert not into.exists()
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_a01_referencias_fora_inventario_e_membro_extra(
        tmp_path, mod, capsys):
    into = tmp_path / "destino"
    for meta in (
        {"sqlite_snapshot": {"../fora.db": "raw"}},
        {"sqlite_linhas": {"../fora.db": {"t": 1}}},
        {"externos": [{"arquivo": "../fora.db", "origem": "x",
                       "papel": "MUSE_RESPONSES_DB", "modo": "raw"}]},
        {"externos": [{"arquivo": "ok.txt", "origem": 123,
                       "papel": "extra_file"}]},
    ):
        arq = _zip(tmp_path / "ref.zip", {"ok.txt": b"ok"}, **meta)
        assert mod.main(["--restore", str(arq), "--into", str(into),
                         "--force"]) == 1
        assert _json(capsys)["ok"] is False
        assert not into.exists()

    extra = _zip(tmp_path / "extra.zip", {"ok.txt": b"ok"})
    with zipfile.ZipFile(extra, "a") as zf:
        zf.writestr("nao-declarado.txt", b"extra")
    assert mod.main(["--restore", str(extra), "--into", str(into)]) == 1
    assert _json(capsys)["ok"] is False
    assert not into.exists()
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_a01_colisao_normalizacao_unicode_recusada(tmp_path, mod, capsys):
    nfc = "caf\u00e9.txt"
    nfd = "cafe\u0301.txt"
    arq = _zip(tmp_path / "unicode.zip", {nfc: b"1", nfd: b"2"})
    into = tmp_path / "destino"
    assert mod.main(["--restore", str(arq), "--into", str(into)]) == 1
    assert _json(capsys)["ok"] is False
    assert not into.exists()


def test_a01_zip_symlink_recusado(tmp_path, mod, capsys):
    arq = tmp_path / "link.zip"
    info = zipfile.ZipInfo("link.txt")
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(arq, "w") as zf:
        zf.writestr(info, b"alvo")
        zf.writestr("manifest.json", json.dumps(
            _manifest({"link.txt": b"alvo"})))
    into = tmp_path / "destino"
    assert mod.main(["--restore", str(arq), "--into", str(into)]) == 1
    assert _json(capsys)["ok"] is False
    assert not into.exists()
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_a01_symlink_preexistente_no_destino_sem_escrita_externa(
        tmp_path, mod, capsys):
    fora = tmp_path / "fora"
    fora.mkdir()
    sentinela = fora / "escape.txt"
    sentinela.write_bytes(b"fora-intacto")
    into = tmp_path / "destino"
    into.mkdir()
    link = into / "link"
    try:
        os.symlink(fora, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("sem permissao para criar symlink/schar neste Windows")
    archive = _zip(tmp_path / "sym.zip", {"link/escape.txt": b"ataque"})
    assert mod.main(["--restore", str(archive), "--into", str(into),
                     "--force"]) == 1
    payload = _json(capsys)
    assert payload["ok"] is False
    assert sentinela.read_bytes() == b"fora-intacto"
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_a02_zero_byte_canonico_e_corrompido_sem_traceback(
        tmp_path, mod, capsys):
    into = tmp_path / "destino"
    into.mkdir()
    (into / "sentinel.bin").write_bytes(b"keep")
    antes = _snapshot_tree(into)
    # 0 bytes em modo raw (schema recusa antes do staging)
    arq0 = _zip(tmp_path / "zero.zip", {"responses_store.db": b""},
                sqlite_snapshot={"responses_store.db": "raw"})
    assert mod.main(["--restore", str(arq0), "--into", str(into),
                     "--force"]) == 1
    assert _json(capsys)["ok"] is False
    assert _snapshot_tree(into) == antes
    assert not list(tmp_path.glob(".restore-staging-*"))

    # corrompido nao-vazio em raw canonico: quick_check estruturado
    arq1 = _zip(tmp_path / "corrupt.zip",
                {"responses_store.db": b"isto nao e sqlite"},
                sqlite_snapshot={"responses_store.db": "raw"})
    assert mod.main(["--restore", str(arq1), "--into", str(into),
                     "--force"]) == 1
    saida = capsys.readouterr()
    assert "Traceback" not in saida.err and "Traceback" not in saida.out
    payload = json.loads(saida.out.strip().splitlines()[-1])
    assert payload["ok"] is False
    assert _snapshot_tree(into) == antes
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_a02_schema_manifest_json_duplicado_e_tipos(tmp_path, mod, capsys):
    into = tmp_path / "destino"
    arq = tmp_path / "dupkey.zip"
    texto = ('{"files": {"a.txt": {"sha256": "%s", "size": 1}}, '
             '"files": {"b.txt": {"sha256": "%s", "size": 1}}}'
             % ("0" * 64, "0" * 64))
    with zipfile.ZipFile(arq, "w") as zf:
        zf.writestr("a.txt", b"a")
        zf.writestr("manifest.json", texto)
    assert mod.main(["--restore", str(arq), "--into", str(into)]) == 1
    assert "duplicada" in _json(capsys)["erro"]
    assert not into.exists()

    for manifest in (
        [],
        {"files": []},
        {"files": {"a.txt": {"sha256": "x" * 64, "size": True}}},
        {"files": {"a.txt": {"sha256": "x" * 64, "size": -1}}},
        {"files": {"a.txt": {"sha256": "x" * 64, "size": 1}},
         "sqlite_snapshot": []},
        {"files": {"a.txt": {"sha256": "x" * 64, "size": 1}},
         "externos": "nao-lista"},
        {"files": {"a.txt": {"sha256": "x" * 64, "size": 1}},
         "externos": [{"arquivo": "a.txt", "origem": "x", "modo": []}]},
    ):
        arquivo = tmp_path / "schema.zip"
        with zipfile.ZipFile(arquivo, "w") as zf:
            zf.writestr("a.txt", b"a")
            zf.writestr("manifest.json", json.dumps(manifest))
        assert mod.main(["--restore", str(arquivo), "--into", str(into)]) == 1
        assert _json(capsys)["ok"] is False
        assert not into.exists()


def test_a02_zip_compressao_desconhecida_e_criptografado_viram_json(
        tmp_path, mod, capsys):
    into = tmp_path / "destino"
    into.mkdir()
    (into / "sentinel.bin").write_bytes(b"keep")
    antes = _snapshot_tree(into)
    arq = _zip(tmp_path / "unknown.zip", {"a.txt": b"conteudo"})

    def _metodo_desconhecido(dados, pos, tipo, nome, off_metodo, off_flag):
        if nome == "a.txt":
            dados[pos + off_metodo:pos + off_metodo + 2] = (99).to_bytes(
                2, "little")

    _patch_zip_members(arq, _metodo_desconhecido)
    assert mod.main(["--restore", str(arq), "--into", str(into),
                     "--force"]) == 1
    payload = _json(capsys)
    assert payload["ok"] is False
    assert "nao suportado" in payload["erro"]
    assert _snapshot_tree(into) == antes
    assert not list(tmp_path.glob(".restore-staging-*"))

    enc = _zip(tmp_path / "enc.zip", {"a.txt": b"conteudo"})

    def _criptografar(dados, pos, tipo, nome, off_metodo, off_flag):
        if nome == "a.txt":
            flag = int.from_bytes(
                dados[pos + off_flag:pos + off_flag + 2], "little")
            dados[pos + off_flag:pos + off_flag + 2] = (
                flag | 0x1).to_bytes(2, "little")

    _patch_zip_members(enc, _criptografar)
    assert mod.main(["--restore", str(enc), "--into", str(into),
                     "--force"]) == 1
    payload = _json(capsys)
    assert payload["ok"] is False
    assert "criptografado" in payload["erro"]
    assert _snapshot_tree(into) == antes


def test_a02_sqlite_validacao_usa_uri_readonly(tmp_path, mod, monkeypatch):
    db = tmp_path / "teste.db"
    _mvk_db(db)
    chamadas = []
    original = mod.sqlite3.connect

    def _connect(database, *args, **kwargs):
        chamadas.append((str(database), kwargs))
        return original(database, *args, **kwargs)

    monkeypatch.setattr(mod.sqlite3, "connect", _connect)
    assert mod._quick_check_sqlite(db) == "ok"
    contagens, _ = mod._contar_linhas_db_path(db)
    assert contagens == {"t": 1}
    assert chamadas
    for database, kwargs in chamadas:
        assert kwargs.get("uri") is True
        assert database.endswith("?mode=ro")
        assert "immutable" not in database


def test_a03_origem_do_manifest_nunca_e_autorizacao(tmp_path, mod, capsys,
                                                     monkeypatch):
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    state = _estado_minimo(tmp_path)
    externo = tmp_path / "segredo.txt"
    externo.write_bytes(b"conteudo-externo")
    saida_bk = tmp_path / "bk"
    assert mod.main(["--state-dir", str(state), "--out", str(saida_bk),
                     "--extra-file", str(externo)]) == 0
    backup = _json(capsys)
    assert backup["ok"] is True
    zpath = saida_bk / backup["zip"]

    # origem gravada e apenas metadado: restore padrao nao a toca
    externo.write_bytes(b"origem-intocada")
    destino = tmp_path / "restaurado"
    assert mod.main(["--restore", str(zpath), "--into", str(destino)]) == 0
    saida = _json(capsys)
    assert externo.read_bytes() == b"origem-intocada"
    assert (destino / "segredo.txt").read_bytes() == b"conteudo-externo"
    assert saida["externos_no_destino"] == ["segredo.txt"]
    assert "reapontar" in saida["instrucao_externos"]

    # flag antiga recusada com migracao, sem escrever em lugar algum
    destino2 = tmp_path / "nao-criado"
    assert mod.main(["--restore", str(zpath), "--into", str(destino2),
                     "--restaurar-externos-na-origem"]) == 1
    erro = _json(capsys)
    assert erro["ok"] is False
    assert "--restaurar-externo" in erro["erro"]
    assert externo.read_bytes() == b"origem-intocada"
    assert not destino2.exists()


def test_a03_mapeamento_explicito_sobrescrita_e_sqlite_servico_parado(
        tmp_path, mod, capsys, monkeypatch):
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    state = _estado_minimo(tmp_path)
    txt = tmp_path / "externo.txt"
    txt.write_bytes(b"texto")
    db_ext = tmp_path / "banco-externo.db"
    _mvk_db(db_ext, "externo")
    out = tmp_path / "bk"
    assert mod.main(["--state-dir", str(state), "--out", str(out),
                     "--extra-file", str(txt), "--extra-db", str(db_ext)]) == 0
    backup = _json(capsys)
    zpath = out / backup["zip"]

    # texto raw: mapeamento explicito funciona; principal fica em --into
    alvo_txt = tmp_path / "novo" / "texto.txt"
    destino = tmp_path / "dest1"
    assert mod.main(["--restore", str(zpath), "--into", str(destino),
                     "--restaurar-externo", f"externo.txt={alvo_txt}"]) == 0
    saida = _json(capsys)
    assert alvo_txt.read_bytes() == b"texto"
    assert (destino / "externo.txt").read_bytes() == b"texto"
    assert saida["externos_restaurados"] == [
        {"arquivo": "externo.txt", "destino": str(alvo_txt)}]

    # destino externo existente recusado sem --sobrescrever-externos
    alvo_txt.write_bytes(b"antigo")
    destino2 = tmp_path / "dest2"
    assert mod.main(["--restore", str(zpath), "--into", str(destino2),
                     "--restaurar-externo", f"externo.txt={alvo_txt}"]) == 1
    assert _json(capsys)["ok"] is False
    assert alvo_txt.read_bytes() == b"antigo"
    assert not destino2.exists()
    assert mod.main(["--restore", str(zpath), "--into", str(destino2),
                     "--restaurar-externo", f"externo.txt={alvo_txt}",
                     "--sobrescrever-externos"]) == 0
    _json(capsys)
    assert alvo_txt.read_bytes() == b"texto"

    # SQLite externo mapeado exige confirmacao --servico-parado
    alvo_db = tmp_path / "novo-banco.db"
    destino3 = tmp_path / "dest3"
    assert mod.main(["--restore", str(zpath), "--into", str(destino3),
                     "--restaurar-externo",
                     f"banco-externo.db={alvo_db}"]) == 1
    erro = _json(capsys)
    assert "--servico-parado" in erro["erro"]
    assert not alvo_db.exists() and not destino3.exists()
    assert mod.main(["--restore", str(zpath), "--into", str(destino3),
                     "--restaurar-externo",
                     f"banco-externo.db={alvo_db}",
                     "--servico-parado"]) == 0
    saida = _json(capsys)
    assert saida["externos_restaurados"][0]["arquivo"] == "banco-externo.db"
    con = sqlite3.connect(str(alvo_db))
    try:
        assert con.execute("SELECT v FROM t").fetchone()[0] == "externo"
    finally:
        con.close()

    # sidecar preexistente no alvo SQLite e recusado mesmo com overwrite
    alvo_side = tmp_path / "com-sidecar.db"
    _mvk_db(alvo_side, "antigo")
    wal = Path(str(alvo_side) + "-wal")
    wal.write_bytes(b"wal-antigo")
    sentinela_db = alvo_side.read_bytes()
    destino4 = tmp_path / "dest4"
    assert mod.main(["--restore", str(zpath), "--into", str(destino4),
                     "--restaurar-externo",
                     f"banco-externo.db={alvo_side}",
                     "--servico-parado", "--sobrescrever-externos"]) == 1
    erro = _json(capsys)
    assert "sidecar" in erro["erro"]
    assert alvo_side.read_bytes() == sentinela_db
    assert wal.read_bytes() == b"wal-antigo"
    assert not destino4.exists()


def test_a03_sidecar_preexistente_canonico_recusado(tmp_path, mod, capsys):
    state = _estado_minimo(tmp_path)
    _mvk_db(state / "responses_store.db", "v1")
    out = tmp_path / "bk"
    assert mod.main(["--state-dir", str(state), "--out", str(out)]) == 0
    zpath = out / _json(capsys)["zip"]
    into = tmp_path / "destino"
    into.mkdir()
    (into / "responses_store.db").write_bytes(b"antigo")
    wal = into / "responses_store.db-wal"
    wal.write_bytes(b"wal-antigo")
    antes = _snapshot_tree(into)
    assert mod.main(["--restore", str(zpath), "--into", str(into),
                     "--force"]) == 1
    erro = _json(capsys)
    assert "sidecar" in erro["erro"]
    assert _snapshot_tree(into) == antes
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_a02_a03_falha_segunda_publicacao_reverte_destino_existente(
        tmp_path, mod, capsys, monkeypatch):
    arq = _zip(tmp_path / "dois.zip", {"a.txt": b"novo-a",
                                       "b.txt": b"novo-b"})
    into = tmp_path / "destino"
    into.mkdir()
    (into / "a.txt").write_bytes(b"velho-a")
    (into / "b.txt").write_bytes(b"velho-b")
    (into / "sentinel.bin").write_bytes(b"sentinel")
    antes = _snapshot_tree(into)
    alvo_b = into / "b.txt"
    original = mod.os.replace

    def _replace_falha(src, dst):
        if Path(str(dst)) == alvo_b and any(
                p.startswith(".restore-staging-") for p in Path(src).parts):
            raise OSError("falha injetada na segunda publicacao")
        return original(src, dst)

    monkeypatch.setattr(mod.os, "replace", _replace_falha)
    assert mod.main(["--restore", str(arq), "--into", str(into),
                     "--force"]) == 1
    payload = _json(capsys)
    assert payload["ok"] is False
    assert "falha injetada" in payload["erro"]
    assert payload["estado_publicacao"] == "revertido"
    assert payload["arquivos_publicados"] == []
    assert payload["modo_publicacao"] == "rollback_arquivo_a_arquivo"
    assert payload["limpeza"] == "ok"
    assert _snapshot_tree(into) == antes
    assert not list(tmp_path.glob(".restore-staging-*"))
    assert not list(tmp_path.glob(".restore-journal-*"))


def test_a03_falha_externa_reverte_destino_novo_e_sem_sujidade(
        tmp_path, mod, capsys, monkeypatch):
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    state = _estado_minimo(tmp_path)
    ext = tmp_path / "ext.txt"
    ext.write_bytes(b"externo")
    out = tmp_path / "bk"
    assert mod.main(["--state-dir", str(state), "--out", str(out),
                     "--extra-file", str(ext)]) == 0
    zpath = out / _json(capsys)["zip"]
    destino = tmp_path / "destino-novo"
    alvo = tmp_path / "externo-destino.txt"
    original_copy = mod.shutil.copyfile

    def _copy_falha(src, dst, *args, **kwargs):
        if Path(str(dst)).name.startswith(".restore-ext-"):
            raise OSError("falha externa injetada")
        return original_copy(src, dst, *args, **kwargs)

    monkeypatch.setattr(mod.shutil, "copyfile", _copy_falha)
    assert mod.main(["--restore", str(zpath), "--into", str(destino),
                     "--restaurar-externo", f"ext.txt={alvo}"]) == 1
    payload = _json(capsys)
    assert payload["ok"] is False
    assert "falha externa" in payload["erro"]
    assert payload["estado_publicacao"] == "revertido"
    assert payload["arquivos_publicados"] == []
    assert payload["externos_restaurados"] == []
    assert not destino.exists() and not alvo.exists()
    assert not list(tmp_path.glob(".restore-staging-*"))
    assert not list(tmp_path.glob(".restore-journal-*"))
    assert not list(tmp_path.rglob(".restore-ext-*"))


def test_a07_dedup_papel_interno_env_extra_e_avisos_persistidos(
        tmp_path, mod, capsys, monkeypatch):
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    state = _estado_minimo(tmp_path)
    db = state / "responses_store.db"
    _mvk_db(db, "um")
    monkeypatch.setenv("MUSE_RESPONSES_DB", str(db))
    out = tmp_path / "bk"
    assert mod.main(["--state-dir", str(state), "--out", str(out),
                     "--extra-file", str(db),
                     "--extra-file", str(db)]) == 0
    backup = _json(capsys)
    zpath = out / backup["zip"]
    with zipfile.ZipFile(zpath) as zf:
        nomes = zf.namelist()
        manifest = json.loads(zf.read("manifest.json"))
    assert nomes.count("responses_store.db") == 1
    assert not any(n.startswith("externo/") for n in nomes)
    papeis = {e["papel"] for e in manifest["externos"]
              if e["arquivo"] == "responses_store.db"}
    assert papeis == {"extra_file", "MUSE_RESPONSES_DB"}
    assert len([e for e in manifest["externos"]
                if e["arquivo"] == "responses_store.db"]) == 2
    assert backup["avisos"] == []
    assert backup["avisos_backup"] == []
    assert mod.main(["--verify", str(zpath)]) == 0
    assert _json(capsys)["avisos_backup"] == []
    destino = tmp_path / "restaurado"
    assert mod.main(["--restore", str(zpath), "--into", str(destino)]) == 0
    assert _json(capsys)["avisos_backup"] == []


def test_a07_avisos_ausentes_persistem_backup_verify_restore(
        tmp_path, mod, capsys, monkeypatch):
    monkeypatch.setenv("MUSE_RESPONSES_DB", str(tmp_path / "falta.db"))
    state = _estado_minimo(tmp_path)
    out = tmp_path / "bk"
    assert mod.main([
        "--state-dir", str(state), "--out", str(out),
        "--extra-file", str(tmp_path / "falta-cookie.txt"),
        "--extra-db", str(tmp_path / "falta-db.db")]) == 0
    backup = _json(capsys)
    avisos = backup["avisos"]
    assert any("MUSE_RESPONSES_DB inexistente" in a for a in avisos)
    assert any("--extra-file inexistente" in a for a in avisos)
    assert any("--extra-db inexistente" in a for a in avisos)
    assert backup["avisos_backup"] == avisos
    zpath = out / backup["zip"]
    with zipfile.ZipFile(zpath) as zf:
        manifest = json.loads(zf.read("manifest.json"))
    assert manifest["avisos"] == avisos
    assert manifest["avisos_backup"] == avisos
    assert mod.main(["--verify", str(zpath)]) == 0
    assert _json(capsys)["avisos_backup"] == avisos
    destino = tmp_path / "restaurado"
    assert mod.main(["--restore", str(zpath), "--into", str(destino)]) == 0
    saida = _json(capsys)
    assert saida["avisos_backup"] == avisos
    assert saida["avisos_operacao"] == []


def test_a07_extra_db_invalido_avisa_e_extra_file_generico_restaura(
        tmp_path, mod, capsys, monkeypatch):
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    state = _estado_minimo(tmp_path)
    cookie = tmp_path / "cookies.txt"
    cookie.write_bytes(b"raw-cookie")
    invalido = tmp_path / "invalido.db"
    invalido.write_bytes(b"nao e sqlite")
    out = tmp_path / "bk"
    assert mod.main(["--state-dir", str(state), "--out", str(out),
                     "--extra-file", str(cookie),
                     "--extra-db", str(invalido)]) == 0
    backup = _json(capsys)
    assert len(backup["avisos"]) == 1
    assert "--extra-db em modo raw" in backup["avisos"][0]
    assert "invalido.db" in backup["avisos"][0]
    assert not any("cookies.txt" in a for a in backup["avisos"])
    with zipfile.ZipFile(out / backup["zip"]) as zf:
        manifest = json.loads(zf.read("manifest.json"))
    por_arq = {e["arquivo"]: e for e in manifest["externos"]}
    assert por_arq["invalido.db"]["modo"] == "raw"
    assert por_arq["invalido.db"]["papel"] == "extra_db"
    assert por_arq["cookies.txt"]["modo"] == "raw"

    # --extra-file cru nao-SQLite continua evidencia restauravel sem aviso
    state2 = _estado_minimo(tmp_path / "segundo")
    out2 = tmp_path / "bk2"
    assert mod.main(["--state-dir", str(state2), "--out", str(out2),
                     "--extra-file", str(invalido)]) == 0
    backup2 = _json(capsys)
    assert backup2["avisos"] == []
    destino = tmp_path / "restaurado"
    assert mod.main(["--restore", str(out2 / backup2["zip"]),
                     "--into", str(destino)]) == 0
    saida = _json(capsys)
    assert saida["ok"] is True
    assert (destino / "invalido.db").read_bytes() == b"nao e sqlite"


def test_a07_sidecar_colidido_observavel_manifest_e_saida(
        tmp_path, mod, capsys, monkeypatch):
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    state = _estado_minimo(tmp_path)
    (state / "meu.db").write_bytes(b"interno")
    (state / "externo").mkdir()
    (state / "externo" / "meu.db-wal").write_bytes(b"wal-interno")
    ext_dir = tmp_path / "fora"
    ext_dir.mkdir()
    ext = ext_dir / "meu.db"
    ext.write_bytes(b"externo-principal")
    (ext_dir / "meu.db-wal").write_bytes(b"wal-externo")
    out = tmp_path / "bk"
    assert mod.main(["--state-dir", str(state), "--out", str(out),
                     "--extra-file", str(ext)]) == 0
    backup = _json(capsys)
    colidido = "externo/meu.db-wal"
    assert backup["sidecars_colididos"] == [colidido]
    assert any("sidecar externo nao incluido" in a and colidido in a
               for a in backup["avisos"])
    with zipfile.ZipFile(out / backup["zip"]) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        assert manifest["sidecars_colididos"] == [colidido]
        assert zf.read(colidido) == b"wal-interno"
    assert manifest["avisos"] == backup["avisos"]


def test_a02_backup_canonico_zero_bytes_avisa_raw_e_restore_recusa(
        tmp_path, mod, capsys, monkeypatch):
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    state = _estado_minimo(tmp_path)
    (state / "responses_store.db").write_bytes(b"")
    out = tmp_path / "bk"
    assert mod.main(["--state-dir", str(state), "--out", str(out)]) == 0
    backup = _json(capsys)
    assert any("responses_store.db" in a and "raw" in a
               for a in backup["avisos"])
    zpath = out / backup["zip"]
    with zipfile.ZipFile(zpath) as zf:
        manifest = json.loads(zf.read("manifest.json"))
    assert manifest["sqlite_snapshot"]["responses_store.db"] == "raw"
    assert mod.main(["--verify", str(zpath)]) == 0
    assert _json(capsys)["avisos_backup"] == backup["avisos"]
    destino = tmp_path / "restaurado"
    assert mod.main(["--restore", str(zpath), "--into", str(destino)]) == 1
    payload = _json(capsys)
    assert payload["ok"] is False
    assert not destino.exists()
    assert not list(tmp_path.glob(".restore-staging-*"))


@pytest.mark.parametrize("label", [
    "../../escape", "..\\escape", "sub/dir", "C:evil", "x..y",
    "termina.", "termina ", "com\x00nul", "a:b",
])
def test_label_perigoso_recusado_sem_escapar_out_dir(
        tmp_path, mod, capsys, label):
    state = _estado_minimo(tmp_path)
    out = tmp_path / "bk" / "sub"
    assert mod.main(["--state-dir", str(state), "--out", str(out),
                     "--label", label]) == 1
    payload = _json(capsys)
    assert payload["ok"] is False
    assert not list(tmp_path.glob("**/*.zip"))


@pytest.mark.skipif(os.name != "nt", reason="junction Windows")
def test_junction_real_na_publicacao_nao_toca_irmao(tmp_path, mod, capsys):
    import subprocess
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "proof.txt"
    sentinel.write_bytes(b"outside-original")
    into = tmp_path / "destination"
    into.mkdir()
    link = into / "linked"
    result = subprocess.run(
        ["cmd", "/d", "/c", "mklink", "/J", str(link), str(outside)],
        capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    try:
        archive = _zip(tmp_path / "junction.zip", {"linked/proof.txt": b"new"})
        assert mod.main([
            "--restore", str(archive), "--into", str(into), "--force"]) == 1
        assert _json(capsys)["ok"] is False
        assert sentinel.read_bytes() == b"outside-original"
        assert not list(tmp_path.glob(".restore-staging-*"))
    finally:
        os.rmdir(link)  # remove somente a junction sintetica, nunca o alvo


@pytest.mark.parametrize("role", ["extra_db", "MUSE_RESPONSES_DB"])
def test_banco_declarado_raw_nome_nao_canonico_recusado(
        tmp_path, mod, capsys, role):
    archive = _zip(
        tmp_path / "invalid-db.zip", {"database.payload": b"not SQLite"},
        externos=[{"arquivo": "database.payload", "origem": "historical",
                   "papel": role, "modo": "raw"}])
    assert mod.main(["--verify", str(archive)]) == 0
    assert _json(capsys)["ok"] is True
    into = tmp_path / "destination"
    assert mod.main([
        "--restore", str(archive), "--into", str(into)]) == 1
    assert _json(capsys)["ok"] is False
    assert not into.exists()
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_falha_limpeza_nao_mascara_validacao_e_nao_da_sucesso(
        tmp_path, mod, capsys, monkeypatch):
    original = mod.shutil.rmtree
    archive = _zip(
        tmp_path / "invalid.zip", {"responses_store.db": b"not SQLite"})
    into = tmp_path / "destination"

    def fail_cleanup(path, *args, **kwargs):
        raise OSError("synthetic cleanup failure")

    with monkeypatch.context() as mp:
        mp.setattr(mod.shutil, "rmtree", fail_cleanup)
        assert mod.main(["--restore", str(archive), "--into", str(into)]) == 1
        payload = _json(capsys)
    try:
        assert "sqlite quick_check" in payload["erro"]
        assert payload["limpeza"] == "falhou"
        assert payload["erro_limpeza"]
        assert not into.exists()
    finally:
        for created in tmp_path.glob(".restore-staging-*"):
            original(created)

    good = _zip(tmp_path / "valid.zip", {"a.txt": b"synthetic"})
    with monkeypatch.context() as mp:
        mp.setattr(mod.shutil, "rmtree", fail_cleanup)
        assert mod.main(["--restore", str(good), "--into", str(into)]) == 1
        payload = _json(capsys)
    try:
        assert payload["ok"] is False
        assert payload["estado_publicacao"] == "publicado"
        assert payload["arquivos_publicados"] == ["a.txt"]
        assert payload["erro_limpeza"]
        assert (into / "a.txt").read_bytes() == b"synthetic"
    finally:
        for created in tmp_path.glob(".restore-journal-*"):
            original(created)


def test_falha_rollback_preserva_originais_e_journal(
        tmp_path, mod, capsys, monkeypatch):
    into = tmp_path / "destination"
    into.mkdir()
    (into / "a.txt").write_bytes(b"original-a")
    (into / "b.txt").write_bytes(b"original-b")
    archive = _zip(tmp_path / "two.zip", {"a.txt": b"new-a", "b.txt": b"new-b"})
    replace = mod.os.replace

    def fail_publication_and_rollback(source, destination):
        source, destination = Path(source), Path(destination)
        if destination == into / "b.txt" and any(
                p.startswith(".restore-staging-") for p in source.parts):
            raise OSError("synthetic publication failure")
        if destination == into / "a.txt" and source.name.startswith(
                ".restore-original-"):
            raise OSError("synthetic rollback failure")
        return replace(source, destination)

    with monkeypatch.context() as mp:
        mp.setattr(mod.os, "replace", fail_publication_and_rollback)
        assert mod.main([
            "--restore", str(archive), "--into", str(into), "--force"]) == 1
        payload = _json(capsys)
    assert payload["estado_publicacao"] == "parcial"
    assert payload["erro_rollback"]
    assert payload["limpeza"] == "preservada_para_recuperacao"
    journal = Path(payload["journal_recuperacao"])
    assert journal.is_dir()
    originals = payload["originais_preservados"]
    assert len(originals) == 1
    saved = Path(originals[0]["backup"])
    assert saved.read_bytes() == b"original-a"
    assert (into / "b.txt").read_bytes() == b"original-b"
    assert json.loads((journal / "recuperacao.json").read_text(encoding="utf-8"))
    replace(saved, into / "a.txt")  # recuperacao so do sandbox sintetico
    shutil.rmtree(journal)


def test_valueerror_de_publicacao_tambem_dispara_rollback(
        tmp_path, mod, capsys, monkeypatch):
    into = tmp_path / "destination"
    into.mkdir()
    (into / "a.txt").write_bytes(b"old-a")
    archive = _zip(
        tmp_path / "two.zip", {"a.txt": b"new-a", "sub/b.txt": b"new-b"})
    create = mod._criar_dir_seguro

    def fail_second(root, parts, **kwargs):
        if kwargs.get("rotulo") == "publicacao" and parts == ("sub",):
            raise ValueError("synthetic publication validation failure")
        return create(root, parts, **kwargs)

    monkeypatch.setattr(mod, "_criar_dir_seguro", fail_second)
    assert mod.main([
        "--restore", str(archive), "--into", str(into), "--force"]) == 1
    payload = _json(capsys)
    assert payload["estado_publicacao"] == "revertido"
    assert (into / "a.txt").read_bytes() == b"old-a"
    assert not (into / "sub").exists()
    assert not list(tmp_path.glob(".restore-original-*"))


@pytest.mark.parametrize("existing", ["new", "empty", "sentinel"])
def test_validacao_injetada_limpa_e_retry_funciona(
        tmp_path, mod, capsys, monkeypatch, existing):
    db = tmp_path / "source.db"
    _mvk_db(db)
    data = db.read_bytes()
    archive = _zip(
        tmp_path / "valid.zip", {"responses_store.db": data},
        sqlite_snapshot={"responses_store.db": "sqlite_backup_api"})
    into = tmp_path / "destination"
    if existing != "new":
        into.mkdir()
    if existing == "sentinel":
        (into / "sentinel.txt").write_bytes(b"keep")
    before = _snapshot_tree(into) if into.exists() else {}

    def fail_check(path):
        raise sqlite3.DatabaseError("synthetic validation failure")

    with monkeypatch.context() as mp:
        mp.setattr(mod, "_quick_check_sqlite", fail_check)
        assert mod.main([
            "--restore", str(archive), "--into", str(into), "--force"]) == 1
        assert _json(capsys)["ok"] is False
    assert (into.exists()) == (existing != "new")
    assert (_snapshot_tree(into) if into.exists() else {}) == before
    assert not list(tmp_path.glob(".restore-staging-*"))
    assert mod.main([
        "--restore", str(archive), "--into", str(into), "--force"]) == 0
    assert _json(capsys)["ok"] is True
    assert (into / "responses_store.db").read_bytes() == data


def test_falha_primeira_publicacao_nao_cria_destino(
        tmp_path, mod, capsys, monkeypatch):
    # A publicacao de destino novo mudou de os.replace arquivo-a-arquivo
    # para UM _rename_sem_substituir do diretorio validado; a falha e
    # injetada nessa fronteira e o teste prova que ela foi atingida.
    archive = _zip(tmp_path / "valid.zip", {"a.txt": b"synthetic"})
    into = tmp_path / "destination"
    rename = mod._rename_sem_substituir
    chamadas = []

    def fail_rename(source, destination):
        if Path(destination) == into:
            chamadas.append((Path(source), Path(destination)))
            raise OSError("synthetic first publication failure")
        return rename(source, destination)

    monkeypatch.setattr(mod, "_rename_sem_substituir", fail_rename)
    assert mod.main(["--restore", str(archive), "--into", str(into)]) == 1
    payload = _json(capsys)
    assert len(chamadas) == 1, "fronteira de publicacao nao foi atingida"
    assert chamadas[0][0].name.startswith(".restore-staging-")
    assert chamadas[0][1] == into
    assert payload["ok"] is False
    assert payload["modo_publicacao"] == "rename_atomico"
    assert payload["estado_publicacao"] == "revertido"
    assert payload["arquivos_publicados"] == []
    assert not into.exists()
    assert not list(tmp_path.glob(".restore-staging-*"))
    assert not list(tmp_path.glob(".restore-journal-*"))


@pytest.mark.parametrize("operation", ["--restore", "--verify"])
def test_zip_truncado_da_recusa_json(tmp_path, mod, capsys, operation):
    archive = tmp_path / "truncated.zip"
    archive.write_bytes(b"PK\x03\x04truncated")
    into = tmp_path / "destination"
    args = [operation, str(archive)]
    if operation == "--restore":
        args += ["--into", str(into)]
    assert mod.main(args) == 1
    assert _json(capsys)["ok"] is False
    assert not into.exists()


@pytest.mark.skipif(os.name != "nt", reason="alias por junction Windows")
def test_dedup_alias_resolvido_preserva_papeis(tmp_path, mod, capsys, monkeypatch):
    import subprocess
    state = _estado_minimo(tmp_path)
    real = state / "real"
    real.mkdir()
    _mvk_db(real / "database.db")
    alias = state / "alias"
    result = subprocess.run(
        ["cmd", "/d", "/c", "mklink", "/J", str(alias), str(real)],
        capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    try:
        monkeypatch.setenv("MUSE_RESPONSES_DB", str(alias / "database.db"))
        out = tmp_path / "backups"
        assert mod.main([
            "--state-dir", str(state), "--out", str(out),
            "--extra-file", str(real / "database.db")]) == 0
        backup = _json(capsys)
        with zipfile.ZipFile(out / backup["zip"]) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            members = [n for n in archive.namelist() if n.endswith(".db")]
        assert len(members) == 1
        assert {e["papel"] for e in manifest["externos"]
                if e["arquivo"] == members[0]} == {
                    "extra_file", "MUSE_RESPONSES_DB"}
    finally:
        os.rmdir(alias)


@pytest.mark.parametrize("field", [
    "sqlite_snapshot", "sqlite_linhas", "externos", "avisos",
    "row_counts_omitidas",
])
def test_schema_null_nao_substitui_tipo_opcional_ausente(
        tmp_path, mod, capsys, field):
    archive = _zip(tmp_path / "null.zip", {"a.txt": b"x"}, **{field: None})
    assert mod.main(["--verify", str(archive)]) == 1
    assert _json(capsys)["ok"] is False


@pytest.mark.parametrize("text", [
    "[" * 2000 + "0" + "]" * 2000,
    '{"files": {}, "label": NaN}',
])
def test_json_invalido_ou_profundo_da_erro_operacional(
        tmp_path, mod, capsys, text):
    archive = _zip(tmp_path / "json.zip", {}, manifest_text=text)
    assert mod.main(["--verify", str(archive)]) == 1
    assert _json(capsys)["ok"] is False


@pytest.mark.parametrize("collision", ["same", "ancestor", "zip", "main"])
def test_mapeamentos_externos_colidentes_recusam_antes_publicar(
        tmp_path, mod, capsys, collision):
    archive = _zip(
        tmp_path / "sources.zip", {"one.txt": b"one", "two.txt": b"two"},
        externos=[{"arquivo": name, "origem": "historical",
                   "papel": "extra_file", "modo": "raw"}
                  for name in ("one.txt", "two.txt")])
    before = archive.read_bytes()
    into = tmp_path / "destination"
    first = tmp_path / "target"
    second = {"same": first, "ancestor": first / "child",
              "zip": archive, "main": into / "one.txt"}[collision]
    assert mod.main([
        "--restore", str(archive), "--into", str(into),
        "--restaurar-externo", f"one.txt={first}",
        "--restaurar-externo", f"two.txt={second}",
        "--sobrescrever-externos"]) == 1
    payload = _json(capsys)
    assert payload["externos_restaurados"] == []
    assert payload["externos_recusados"] == ["one.txt", "two.txt"]
    assert payload["externos_no_destino"] == []
    assert not into.exists() and not first.exists()
    assert archive.read_bytes() == before


@pytest.mark.parametrize("point", [
    "main-before-replace", "main-after-original-move", "external", "wal",
])
def test_interrupcao_na_publicacao_reverte_sem_apagar_originais(
        tmp_path, mod, capsys, monkeypatch, point):
    into = tmp_path / "destination"
    into.mkdir()
    main = into / "a.txt"
    main.write_bytes(b"old-a")
    external = tmp_path / "target.txt"
    external.write_bytes(b"old-external")
    wal = Path(str(external) + "-wal")
    wal.write_bytes(b"old-wal")
    archive = _zip(
        tmp_path / "sources.zip",
        {"a.txt": b"new-a", "external.txt": b"new-ext",
         "external.txt-wal": b"new-wal"},
        externos=[{"arquivo": "external.txt", "origem": "historical",
                   "papel": "extra_file", "modo": "raw"}])
    replace, copy = mod.os.replace, mod.shutil.copyfile
    failed = False

    def interrupt_replace(source, destination):
        nonlocal failed
        source, destination = Path(source), Path(destination)
        if not failed and point == "main-after-original-move" \
                and source == main \
                and destination.name.startswith(".restore-original-"):
            failed = True
            replace(source, destination)
            raise KeyboardInterrupt("synthetic post-syscall interrupt")
        if not failed and point == "main-before-replace" and destination == main:
            failed = True
            raise KeyboardInterrupt("synthetic pre-replace interrupt")
        return replace(source, destination)

    def interrupt_copy(source, destination, *args, **kwargs):
        nonlocal failed
        name = "external.txt-wal" if point == "wal" else "external.txt"
        if not failed and point in ("external", "wal") \
                and Path(source).name == name \
                and Path(destination).name.startswith(".restore-ext-"):
            failed = True
            raise KeyboardInterrupt("synthetic external interrupt")
        return copy(source, destination, *args, **kwargs)

    monkeypatch.setattr(mod.os, "replace", interrupt_replace)
    monkeypatch.setattr(mod.shutil, "copyfile", interrupt_copy)
    assert mod.main([
        "--restore", str(archive), "--into", str(into), "--force",
        "--restaurar-externo", f"external.txt={external}",
        "--sobrescrever-externos"]) == 1
    payload = _json(capsys)
    assert failed and payload["estado_publicacao"] == "revertido"
    assert _snapshot_tree(into) == {"a.txt": b"old-a"}
    assert external.read_bytes() == b"old-external"
    assert wal.read_bytes() == b"old-wal"
    assert not list(tmp_path.rglob(".restore-original-*"))
    assert not list(tmp_path.glob(".restore-journal-*"))
    assert not list(tmp_path.glob(".restore-staging-*"))


@pytest.mark.parametrize("error", [SystemExit, RuntimeError])
def test_erro_inesperado_reverte_mas_nao_mascara_programacao(
        tmp_path, mod, monkeypatch, error):
    into = tmp_path / "destination"
    into.mkdir()
    target = into / "a.txt"
    target.write_bytes(b"original")
    archive = _zip(tmp_path / "one.zip", {"a.txt": b"new"})
    replace = mod.os.replace

    def fail_once(source, destination):
        if Path(destination) == target and any(
                p.startswith(".restore-staging-") for p in Path(source).parts):
            raise error("synthetic unexpected failure")
        return replace(source, destination)

    monkeypatch.setattr(mod.os, "replace", fail_once)
    with pytest.raises(error, match="synthetic unexpected failure"):
        mod.main(["--restore", str(archive), "--into", str(into), "--force"])
    assert target.read_bytes() == b"original"
    assert not list(tmp_path.rglob(".restore-original-*"))
    assert not list(tmp_path.glob(".restore-journal-*"))


def test_original_ausente_no_rollback_nao_declara_reversao_completa(
        tmp_path, mod, capsys, monkeypatch):
    into = tmp_path / "destination"
    into.mkdir()
    (into / "a.txt").write_bytes(b"old-a")
    target = tmp_path / "external.txt"
    target.write_bytes(b"old-external")
    archive = _zip(
        tmp_path / "two.zip", {"a.txt": b"new-a", "external.txt": b"new-ext"},
        externos=[{"arquivo": "external.txt", "origem": "historical",
                   "papel": "extra_file", "modo": "raw"}])
    copy = mod.shutil.copyfile

    def remove_original_then_fail(source, destination, *args, **kwargs):
        if Path(destination).name.startswith(".restore-ext-"):
            candidates = [p for p in tmp_path.glob(".restore-original-*")
                          if p.read_bytes() == b"old-external"]
            assert len(candidates) == 1
            candidates[0].unlink()  # interferencia SOMENTE no sandbox
            raise OSError("synthetic missing preserved original")
        return copy(source, destination, *args, **kwargs)

    monkeypatch.setattr(mod.shutil, "copyfile", remove_original_then_fail)
    assert mod.main([
        "--restore", str(archive), "--into", str(into), "--force",
        "--restaurar-externo", f"external.txt={target}",
        "--sobrescrever-externos"]) == 1
    payload = _json(capsys)
    assert payload["estado_publicacao"] == "parcial"
    assert str(target) in payload["alvos_nao_revertidos"]
    assert payload["erro_rollback"]
    assert (into / "a.txt").read_bytes() == b"old-a"
    journal = Path(payload["journal_recuperacao"])
    assert journal.is_dir()
    shutil.rmtree(journal)


def test_subdiretorio_manifest_legitimo_e_bytes_preservados(
        tmp_path, mod, capsys):
    files = {"nested/manifest.json": b'{"synthetic": true}',
             "nested/normal.txt": b"\x00normal\xff"}
    archive = _zip(tmp_path / "normal.zip", files)
    into = tmp_path / "destination"
    assert mod.main(["--restore", str(archive), "--into", str(into)]) == 0
    assert _json(capsys)["ok"] is True
    assert _snapshot_tree(into) == files
