"""P10: ensaio isolado de backup/restauracao (scripts/backup_state.py).

Roda o script em subprocesso contra um ESTADO SINTETICO (cookies fake,
db de respostas criado via ResponseStore real, ledger de tarefas
registrado via TaskLedger real com escrita incerta declarada). Nada
toca no estado real do servico nem em credenciais verdadeiras.

O que o ensaio prova (aceite do plano P10 + auditoria 21/12):
1. Restauracao em diretorio NOVO com checksums verificados;
2. Continuidade de previous_response_id com banco de teste;
3. Deteccao de operacao incerta (escrita incerta) apos restart com
   ledger de teste;
4. Backup adulterado (checksum divergente) e REJEITADO antes de
   extrair qualquer byte;
5. PRAGMA quick_check roda no db restaurado — o db viaja por backup
   API do SQLite (ponto-no-tempo consistente com WAL vivo; A3);
6. A2: o default do backup e a MESMA resolucao do servico (MUSE_STATE_
   DIR, senao raiz do repo) — LOCALAPPDATA era a pasta de logs e um
   "ensaio real" dali saida so com logs, sem db/ledger/sessoes;
7. A3: manifest descreve EXATAMENTE os bytes arquivados (uma leitura
   por arquivo) e o zip e reverificado antes de publicar ok=true;
   db vivo com escrita WAL concorrente restaura consistente.
"""

import errno
import json
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import types
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "backup_state.py"

sys.path.insert(0, str(REPO))

from muse.response_store import ResponseStore  # noqa: E402
from muse.task_state import TaskLedger, parse_report  # noqa: E402
from muse.task_state import TaskStop  # noqa: E402


def _roda(*args, timeout=60):
    return subprocess.run([sys.executable, str(SCRIPT), *args],
                          capture_output=True, text=True, timeout=timeout)


def _carrega_script():
    import importlib.util
    spec = importlib.util.spec_from_file_location("backup_state", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _estado_sintetico(tmp: Path) -> Path:
    """Estado sintetico: db com continuidade + ledger com escrita
    incerta persistida + cookies fake (conteudo nunca-real)."""
    state = tmp / "estado"
    state.mkdir()
    (state / "cookies-fake.txt").write_text(
        "# Netscape HTTP Cookie File\n"
        ".exemplo.invalid\tTRUE\t/\tTRUE\t0\tsintetico\tnunca-real\n",
        encoding="utf-8")

    store = ResponseStore(path=state / "responses_store.db")
    try:
        assert store.put("resp-A-continuidade",
                         [{"role": "user", "content": "marcador-sintetico"}])
    finally:
        store.close()

    ledger = TaskLedger(state / "gateway-tasks.json")
    report = parse_report({"id": "tarefa-1", "step": "editar-arquivo",
                           "pending_step": "passo-2-pendente",
                           "writing_uncertain": True})
    try:
        ledger.begin("escopo-sintetico", report, [])
        raise AssertionError("writing_uncertain=True deveria parar a rodada")
    except TaskStop:
        pass  # persistiu ANTES do halt (task_state.py linha ~439)
    return state


def _primeiro_json(texto: str) -> dict:
    return json.loads(texto.strip().splitlines()[-1])


def test_backup_e_restauracao_isolados(tmp_path):
    state = _estado_sintetico(tmp_path)

    r = _roda("--state-dir", str(state), "--out", str(tmp_path / "bk"),
              "--label", "sintetico")
    assert r.returncode == 0, (r.stdout, r.stderr)
    saida = _primeiro_json(r.stdout)
    assert saida["ok"] is True and saida["arquivos"] >= 3
    zips = list((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    assert len(zips) == 1
    zpath = zips[0]
    with zipfile.ZipFile(zpath) as zf:
        manifest = json.loads(zf.read("manifest.json"))
    assert {"cookies-fake.txt", "responses_store.db",
            "gateway-tasks.json"} <= set(manifest["files"])

    # verify-only: rc 0
    r = _roda("--verify", str(zpath))
    assert r.returncode == 0, (r.stdout, r.stderr)

    # restauracao em diretorio NOVO (nunca apontando ao estado ativo)
    destino = tmp_path / "restaurado"
    r = _roda("--restore", str(zpath), "--into", str(destino))
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert _primeiro_json(r.stdout)["sqlite"] == "ok"

    # (2) continuidade de previous_response_id com banco de teste
    store2 = ResponseStore(path=destino / "responses_store.db")
    try:
        hist = store2.get("resp-A-continuidade")
        assert hist is not None
        assert hist[0]["content"] == "marcador-sintetico"
        assert store2.degraded_reason is None
    finally:
        store2.close()

    # (3) operacao incerta detectavel apos restart (ledger de teste):
    # registro sobreviveu com uncertain=True — o proximo begin paga a
    # parada em vez de fingir passo novo
    ledger2 = TaskLedger(destino / "gateway-tasks.json")
    assert ledger2.has_active("escopo-sintetico") is True
    rec = ledger2._tasks["escopo-sintetico"]["tarefa-1"]
    assert rec["uncertain"] is True and rec["closed"] is False

    # destino nao-vazio sem --force: recusado (protecao do estado ativo)
    r = _roda("--restore", str(zpath), "--into", str(destino))
    assert r.returncode == 1 and "nao vazio" in r.stdout


def test_backup_adulterado_rejeitado_antes_de_extrair(tmp_path):
    state = _estado_sintetico(tmp_path)
    r = _roda("--state-dir", str(state), "--out", str(tmp_path / "bk"))
    assert r.returncode == 0
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))

    # adultera UM byte de um arquivo mantendo o manifest antigo
    with zipfile.ZipFile(zpath) as zf:
        nomes = [n for n in zf.namelist() if n != "manifest.json"]
        alvo = nomes[0]
        conteudo = {n: zf.read(n) for n in zf.namelist()}
    bytes_alt = bytearray(conteudo[alvo])
    bytes_alt[0] ^= 0xFF
    conteudo[alvo] = bytes(bytes_alt)
    zTam = tmp_path / "adulterado.zip"
    with zipfile.ZipFile(zTam, "w", zipfile.ZIP_DEFLATED) as zf:
        for nome, data in conteudo.items():
            zf.writestr(nome, data)

    destino = tmp_path / "restaurado2"
    r = _roda("--restore", str(zTam), "--into", str(destino))
    assert r.returncode == 1
    assert "checksum divergiu" in r.stdout
    assert not destino.exists() or not any(destino.iterdir())

    # verify tambem reprova
    r = _roda("--verify", str(zTam))
    assert r.returncode == 1


# ---------- A2 (auditoria 21/12): resolucao de caminho do estado ----------

def test_backup_default_dir_e_a_mesma_resolucao_do_servico(tmp_path,
                                                           monkeypatch):
    mod = _carrega_script()
    # sem MUSE_STATE_DIR: raiz do repo, ao lado do server.py — a pasta
    # de estado REAL do servico (LOCALAPPDATA so tem logs do launcher;
    # o ensaio da rodada 3 dali saida so com logs e fingiu recuperar
    # estado que nao estava la)
    monkeypatch.delenv("MUSE_STATE_DIR", raising=False)
    assert mod._estado_padrao() == REPO
    # com MUSE_STATE_DIR: vence (Docker/volume, igual ao servico)
    monkeypatch.setenv("MUSE_STATE_DIR", str(tmp_path))
    assert mod._estado_padrao() == tmp_path


def test_backup_lista_arquivos_esperados_na_saida(tmp_path):
    state = _estado_sintetico(tmp_path)
    r = _roda("--state-dir", str(state), "--out", str(tmp_path / "bk"))
    saida = _primeiro_json(r.stdout)
    esperado = saida["esperados"]
    # o ensaio SABE o que entrou: db, ledger e cookies presentes;
    # sessions/api-key/nodes ausentes aparecem como false (estado
    # sintetico minimo) — nenhum "ok" sem a lista
    assert esperado["responses_store.db"] is True
    assert esperado["gateway-tasks.json"] is True
    assert isinstance(esperado, dict)
    # db vivo via backup API (A3) — visivel na saida
    assert saida["sqlite"]["responses_store.db"] == "sqlite_backup_api"


def test_backup_restaurado_era_o_estado_listado(tmp_path):
    # restauracao declara de novo os esperados — o consumidor confere
    # IDENTIDADE do artefato antes de declarar recuperacao
    state = _estado_sintetico(tmp_path)
    r = _roda("--state-dir", str(state), "--out", str(tmp_path / "bk"))
    assert r.returncode == 0
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    destino = tmp_path / "restaurado"
    r = _roda("--restore", str(zpath), "--into", str(destino))
    saida = _primeiro_json(r.stdout)
    assert saida["ok"] is True
    assert saida["esperados"]["responses_store.db"] is True
    assert saida["esperados"]["gateway-tasks.json"] is True
    assert saida["esperados"]["sessions.json"] is False


# ---------- A3 (auditoria 21/12): consistencia do snapshot ----------

def test_manifest_descreve_os_bytes_arquivados(tmp_path):
    # A3: cada arquivo e lido UMA vez — mutacao da fonte DEPOIS do
    # backup nao muda o que o manifest descreve nem o conteudo do zip
    state = tmp_path / "estado"
    state.mkdir()
    (state / "sessions.json").write_text('{"v": 1}', encoding="utf-8")
    r = _roda("--state-dir", str(state), "--out", str(tmp_path / "bk"))
    assert r.returncode == 0, (r.stdout, r.stderr)
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    (state / "sessions.json").write_text('{"v": 2}', encoding="utf-8")
    # verify sobre o zip recem-criado: ok (manifest == bytes arquivados)
    assert _roda("--verify", str(zpath)).returncode == 0
    with zipfile.ZipFile(zpath) as zf:
        assert json.loads(zf.read("sessions.json")) == {"v": 1}


def test_snapshot_db_vivo_com_escrita_wal_concorrente(tmp_path):
    # A3: escrita WAL concorrente durante o backup — o snapshot via
    # backup API e um ponto-no-tempo consistente: verify ok, quick_check
    # ok e as linhas escritas ANTES do backup estao no restaurado
    db = tmp_path / "responses_store.db"
    con = sqlite3.connect(str(db))
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    con.commit()
    con.close()
    stop = threading.Event()
    primeira_linha = threading.Event()

    def escritor():
        # conexao propria da thread (sqlite: check_same_thread por
        # default — conexao criada em outra thread rejeita uso aqui)
        conw = sqlite3.connect(str(db))
        conw.execute("PRAGMA journal_mode=WAL")
        i = 0
        while not stop.is_set():
            conw.execute("INSERT INTO t (v) VALUES (?)", (f"linha-{i}",))
            conw.commit()
            if i == 0:
                primeira_linha.set()
            i += 1
            time.sleep(0.001)
        conw.close()

    th = threading.Thread(target=escritor)
    th.start()
    try:
        assert primeira_linha.wait(10), "sem commit confirmado antes do snapshot"
        r = _roda("--state-dir", str(tmp_path), "--out", str(tmp_path / "bk"))
    finally:
        stop.set()
        th.join()
    assert r.returncode == 0, (r.stdout, r.stderr)
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    # verify sobre o zip RECÉM-criado (a falha original da auditoria:
    # ok=true com zip inconsistente)
    assert _roda("--verify", str(zpath)).returncode == 0
    destino = tmp_path / "restaurado"
    r = _roda("--restore", str(zpath), "--into", str(destino))
    saida = _primeiro_json(r.stdout)
    assert saida["ok"] is True and saida["sqlite"] == "ok", saida
    conr = sqlite3.connect(str(destino / "responses_store.db"))
    try:
        n = conr.execute("SELECT COUNT(*) FROM t").fetchone()[0]
        assert conr.execute("SELECT v FROM t WHERE id=1").fetchone() == ("linha-0",)
    finally:
        conr.close()
    assert n >= 1  # linhas do ponto-no-tempo sobreviveram
    # sidecars do db VIVO nao viajaram (snapshot auto-contido, A3)
    with zipfile.ZipFile(zpath) as zf:
        nomes = set(zf.namelist())
    assert "responses_store.db-wal" not in nomes
    assert "responses_store.db-shm" not in nomes


def test_extra_file_inclui_arquivo_externo(tmp_path):
    # A2: cookies/estado fora do state dir entram via --extra-file
    state = tmp_path / "estado"
    state.mkdir()
    (state / "sessions.json").write_text("{}", encoding="utf-8")
    cookies = tmp_path / "cookies-externos.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n"
                       ".exemplo.invalid\tTRUE\t/\tTRUE\t0\tsintetico\n",
                       encoding="utf-8")
    r = _roda("--state-dir", str(state), "--out", str(tmp_path / "bk"),
              "--extra-file", str(cookies))
    saida = _primeiro_json(r.stdout)
    assert saida["ok"] is True
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    with zipfile.ZipFile(zpath) as zf:
        assert "cookies-externos.txt" in zf.namelist()


# ---------- R2 (auditoria): db externo no MESMO pipeline SQLite ----------

def test_backup_db_externo_wal_preserva_dados_commitados(tmp_path,
                                                         monkeypatch):
    # R2: MUSE_RESPONSES_DB fora do state dir e SQLite -> backup API
    # (nao read_bytes). Linha commitada vive SO no WAL (autocheckpoint=0,
    # checkpoint TRUNCATE antes do INSERT) com a conexao de origem ABERTA:
    # copia bruta do .db perderia o dado e ainda daria ok=true.
    mod = _carrega_script()
    state = tmp_path / "estado"
    state.mkdir()
    (state / "sessions.json").write_text("{}", encoding="utf-8")
    ext_dir = tmp_path / "externo"
    ext_dir.mkdir()
    db = ext_dir / "responses_store.db"
    con = sqlite3.connect(str(db))
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA wal_autocheckpoint=0")
        con.execute("CREATE TABLE evidence (id INTEGER PRIMARY KEY, v TEXT)")
        con.commit()
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.execute("INSERT INTO evidence (v) VALUES ('commitado-no-wal')")
        con.commit()
        # origem continua ABERTA durante todo o backup (dado so no -wal)
        assert (ext_dir / "responses_store.db-wal").is_file()
        monkeypatch.setenv("MUSE_RESPONSES_DB", str(db))
        out = tmp_path / "bk"
        assert mod.cmd_backup(state, out, "externo-wal") == 0
    finally:
        con.close()

    zpath = next(out.glob("muse-gateway-estado-*.zip"))
    assert mod.cmd_verify(zpath) == 0
    with zipfile.ZipFile(zpath) as zf:
        nomes = set(zf.namelist())
        manifest = json.loads(zf.read("manifest.json"))
    rel = "responses_store.db"
    assert rel in manifest["files"]
    assert manifest["sqlite_snapshot"][rel] == "sqlite_backup_api"
    # sidecars do db externo vivo nao viajam (snapshot auto-contido)
    assert rel + "-wal" not in nomes and rel + "-shm" not in nomes
    assert manifest["externos"] == [{
        "arquivo": rel,
        "origem": str(db.resolve()),
        "papel": "MUSE_RESPONSES_DB",
        "modo": "sqlite_backup_api",
    }]
    assert manifest["sqlite_linhas"][rel]["evidence"] == 1
    assert manifest["row_counts_omitidas"] == []

    destino = tmp_path / "restaurado"
    assert mod.cmd_restore(zpath, destino, False) == 0
    conr = sqlite3.connect(str(destino / rel))
    try:
        n = conr.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
        qc = conr.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        conr.close()
    assert n == 1
    assert qc == "ok"


def test_restore_falha_se_linhas_divergem(tmp_path):
    # R2: checksum valido continua valido (manifest nao entra em files),
    # mas sqlite_linhas adulterado diverge da recontagem pos-extracao.
    state = _estado_sintetico(tmp_path)
    r = _roda("--state-dir", str(state), "--out", str(tmp_path / "bk"))
    assert r.returncode == 0, (r.stdout, r.stderr)
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    with zipfile.ZipFile(zpath) as zf:
        conteudo = {n: zf.read(n) for n in zf.namelist()}
    manifest = json.loads(conteudo["manifest.json"])
    assert manifest["sqlite_linhas"]["responses_store.db"]["responses"] == 1
    manifest["sqlite_linhas"]["responses_store.db"]["responses"] = 999
    conteudo["manifest.json"] = json.dumps(
        manifest, indent=1, sort_keys=True).encode("utf-8")
    zbad = tmp_path / "linhas-divergentes.zip"
    with zipfile.ZipFile(zbad, "w", zipfile.ZIP_DEFLATED) as zf:
        for nome, data in conteudo.items():
            zf.writestr(nome, data)
    assert _roda("--verify", str(zbad)).returncode == 0
    destino = tmp_path / "restaurado-div"
    r = _roda("--restore", str(zbad), "--into", str(destino))
    assert r.returncode == 1, (r.stdout, r.stderr)
    saida = _primeiro_json(r.stdout)
    assert saida["ok"] is False
    assert ("continuidade de registros divergiu: "
            "responses_store.db.responses") in saida["erro"]
    # P5.7: recusa nao deixa arquivo no destino (staging temporario)
    # e o retry limpo, sem --force, funciona no MESMO destino
    assert not destino.exists() or not any(destino.iterdir())
    r = _roda("--restore", str(zpath), "--into", str(destino))
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert (destino / "responses_store.db").is_file()


# ---------- R2: backup de ESTADO nao arquiva codigo do repo ----------

def test_zip_de_estado_nao_contem_codigo(tmp_path):
    raiz = tmp_path / "repo_simulado"
    raiz.mkdir()
    for d in ("docs", "tests", "muse", "scripts", ".github", "backups"):
        (raiz / d).mkdir()
    (raiz / "server.py").write_text("print('codigo')\n", encoding="utf-8")
    (raiz / "docs" / "guia.md").write_text("# doc\n", encoding="utf-8")
    (raiz / "tests" / "test_x.py").write_text(
        "def test_x(): pass\n", encoding="utf-8")
    (raiz / "muse" / "mod.py").write_text("X = 1\n", encoding="utf-8")
    (raiz / "scripts" / "aux.py").write_text("X = 1\n", encoding="utf-8")
    (raiz / ".github" / "ci.yml").write_text("name: ci\n", encoding="utf-8")
    (raiz / "backups" / "velho.zip").write_bytes(b"zip-antigo")
    (raiz / "README.md").write_text("# repo\n", encoding="utf-8")
    (raiz / "requirements.txt").write_text("pytest\n", encoding="utf-8")
    (raiz / "pyproject.toml").write_text("[tool]\n", encoding="utf-8")
    (raiz / ".gitignore").write_text("backups/\n", encoding="utf-8")
    (raiz / "Captura de tela 2026-12-16.png").write_bytes(b"\x89PNG\r\n")
    (raiz / "docker-compose.yml").write_text("services: {}\n",
                                             encoding="utf-8")
    # estado que DEVE entrar (inclusive .db/.json de estado variados)
    con = sqlite3.connect(str(raiz / "responses_store.db"))
    try:
        con.execute("CREATE TABLE responses (id TEXT PRIMARY KEY)")
        con.execute("INSERT INTO responses VALUES ('r1')")
        con.commit()
    finally:
        con.close()
    (raiz / "gateway-tasks.json").write_text("{}", encoding="utf-8")
    (raiz / "sessions.json").write_text("{}", encoding="utf-8")
    (raiz / "gateway-api-key.txt").write_text("chave-sintetica",
                                              encoding="utf-8")
    (raiz / "gateway-nodes.json").write_text("{}", encoding="utf-8")
    (raiz / "gateway-node.json").write_text("{}", encoding="utf-8")
    (raiz / "cookies-muse.txt").write_text(
        "# Netscape HTTP Cookie File\n", encoding="utf-8")
    (raiz / "media_map.json").write_text("{}", encoding="utf-8")

    r = _roda("--state-dir", str(raiz), "--out", str(tmp_path / "bk"))
    assert r.returncode == 0, (r.stdout, r.stderr)
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    with zipfile.ZipFile(zpath) as zf:
        nomes = set(zf.namelist())
    estado = {
        "responses_store.db", "gateway-tasks.json", "sessions.json",
        "gateway-api-key.txt", "gateway-nodes.json", "gateway-node.json",
        "cookies-muse.txt", "media_map.json",
    }
    assert estado <= nomes
    for proibido in (
        "server.py", "README.md", "requirements.txt", "pyproject.toml",
        ".gitignore", "Captura de tela 2026-12-16.png",
        "docker-compose.yml", "docs/guia.md", "tests/test_x.py",
        "muse/mod.py", "scripts/aux.py", ".github/ci.yml",
        "backups/velho.zip",
    ):
        assert proibido not in nomes
    assert not any(n.startswith(("docs/", "tests/", "muse/", "scripts/",
                                 ".github/", "backups/")) for n in nomes)


# ---------- P5: bordas residuais do backup (R2) ----------

def _estado_minimo(tmp: Path) -> Path:
    state = tmp / "estado"
    state.mkdir()
    (state / "sessions.json").write_text("{}", encoding="utf-8")
    return state


def test_p5_responses_db_inexistente_avisa_sem_falhar(tmp_path,
                                                      monkeypatch,
                                                      capsys):
    # P5.1: papel explicito apontando para o vazio = ok + aviso com
    # o papel destacado, nunca sucesso silencioso (e nao falha)
    mod = _carrega_script()
    state = _estado_minimo(tmp_path)
    monkeypatch.setenv("MUSE_RESPONSES_DB",
                       str(tmp_path / "sumiu" / "meu.db"))
    assert mod.cmd_backup(state, tmp_path / "bk", "p5") == 0
    saida = _primeiro_json(capsys.readouterr().out)
    assert saida["ok"] is True
    assert saida["avisos"] == ["MUSE_RESPONSES_DB inexistente: meu.db"]
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    with zipfile.ZipFile(zpath) as zf:
        manifest = json.loads(zf.read("manifest.json"))
    assert manifest["avisos"] == saida["avisos"]
    assert manifest["externos"] == []


def test_p5_externo_raw_avisa_e_sidecars_viajam(tmp_path, monkeypatch,
                                                capsys):
    # P5.2+P5.3+P5.4: texto com nome .db + papel de db = aviso raw;
    # -wal/-shm entram no ZIP como evidencia, mas A02 recusa retomar banco
    # declarado invalido, inclusive se seu nome nao e o canonico.
    mod = _carrega_script()
    state = _estado_minimo(tmp_path)
    ext = tmp_path / "externo"
    ext.mkdir()
    db = ext / "meu.db"
    db.write_text("isto nao e sqlite", encoding="utf-8")
    (ext / "meu.db-wal").write_text("wal-evidencia", encoding="utf-8")
    (ext / "meu.db-shm").write_text("shm-evidencia", encoding="utf-8")
    monkeypatch.setenv("MUSE_RESPONSES_DB", str(db))
    assert mod.cmd_backup(state, tmp_path / "bk", "p5") == 0
    saida = _primeiro_json(capsys.readouterr().out)
    assert saida["ok"] is True
    assert any("MUSE_RESPONSES_DB" in a and "raw" in a
               for a in saida["avisos"]), saida["avisos"]
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    with zipfile.ZipFile(zpath) as zf:
        nomes = set(zf.namelist())
        manifest = json.loads(zf.read("manifest.json"))
    assert {"meu.db", "meu.db-wal", "meu.db-shm"} <= nomes
    assert manifest["externos"][0]["modo"] == "raw"
    destino = tmp_path / "restaurado"
    assert mod.cmd_verify(zpath) == 0
    assert _primeiro_json(capsys.readouterr().out)["avisos_backup"]
    assert mod.cmd_restore(zpath, destino, False) == 1
    saida = _primeiro_json(capsys.readouterr().out)
    assert saida["ok"] is False
    assert "sqlite quick_check" in saida["erro"]
    assert saida["externos_planejados"] == ["meu.db"]
    assert saida["externos_no_destino"] == []
    assert saida["avisos_backup"] == manifest["avisos"]
    assert not destino.exists()
    assert not list(tmp_path.glob(".restore-staging-*"))


def test_p5_externo_zero_bytes_avisa_raw(tmp_path, monkeypatch, capsys):
    # P5.2: arquivo de 0 bytes com papel de db tambem e raw avisado
    mod = _carrega_script()
    state = _estado_minimo(tmp_path)
    db = tmp_path / "vazio.db"
    db.write_bytes(b"")
    monkeypatch.setenv("MUSE_RESPONSES_DB", str(db))
    assert mod.cmd_backup(state, tmp_path / "bk", "p5") == 0
    saida = _primeiro_json(capsys.readouterr().out)
    assert any("MUSE_RESPONSES_DB" in a and "raw" in a
               for a in saida["avisos"]), saida["avisos"]


def _cria_db(path: Path, valor: str) -> None:
    con = sqlite3.connect(str(path))
    try:
        con.execute("CREATE TABLE t (v TEXT)")
        con.execute("INSERT INTO t VALUES (?)", (valor,))
        con.commit()
    finally:
        con.close()


def test_p5_colisao_de_caixa_recusa_externo_com_aviso(tmp_path,
                                                      monkeypatch,
                                                      capsys):
    # interno Outro.db x externo outro.db: num FS case-insensitive
    # colidiriam na restauracao — externo recusado com aviso
    mod = _carrega_script()
    state = _estado_minimo(tmp_path)
    _cria_db(state / "Outro.db", "interno")
    ext = tmp_path / "externo"
    ext.mkdir()
    _cria_db(ext / "outro.db", "externo")
    monkeypatch.setenv("MUSE_RESPONSES_DB", str(ext / "outro.db"))
    assert mod.cmd_backup(state, tmp_path / "bk", "p5") == 0
    saida = _primeiro_json(capsys.readouterr().out)
    assert any("colisao de caixa" in a for a in saida["avisos"]), saida
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    with zipfile.ZipFile(zpath) as zf:
        nomes = set(zf.namelist())
        manifest = json.loads(zf.read("manifest.json"))
    assert "Outro.db" in nomes
    assert "outro.db" not in nomes
    assert not any(n.startswith("externo/") for n in nomes)
    assert manifest["externos"] == []


def test_p5_exclusao_casefold_docs_dockerfile(tmp_path, monkeypatch):
    # P5.5: Docs/, TESTS/, dockerfile, REQUIREMENTS.TXT nao escapam;
    # codigo aninhado sub/server.py ENTRA (trade-off documentado)
    mod = _carrega_script()
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    raiz = tmp_path / "repo_simulado"
    (raiz / "Docs").mkdir(parents=True)
    (raiz / "TESTS").mkdir()
    (raiz / "sub").mkdir()
    (raiz / "Docs" / "guia.txt").write_text("doc", encoding="utf-8")
    (raiz / "TESTS" / "test_x.txt").write_text("t", encoding="utf-8")
    (raiz / "dockerfile").write_text("FROM x", encoding="utf-8")
    (raiz / "REQUIREMENTS.TXT").write_text("pytest", encoding="utf-8")
    (raiz / "sub" / "server.py").write_text("X = 1", encoding="utf-8")
    (raiz / "sessions.json").write_text("{}", encoding="utf-8")
    assert mod.cmd_backup(raiz, tmp_path / "bk", "p5") == 0
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    with zipfile.ZipFile(zpath) as zf:
        nomes = set(zf.namelist())
    assert "Docs/guia.txt" not in nomes
    assert "TESTS/test_x.txt" not in nomes
    assert "dockerfile" not in nomes
    assert "REQUIREMENTS.TXT" not in nomes
    assert "sub/server.py" in nomes  # aninhado entra: documentado
    assert "sessions.json" in nomes


def test_p5_restore_externos_flag_origem(tmp_path, monkeypatch, capsys):
    # A03: origem do manifest NAO e escrita implicitamente; flag antiga
    # recusa com migracao; copia externa exige --restaurar-externo
    # MEMBRO=CAMINHO (e --servico-parado para SQLite).
    mod = _carrega_script()
    state = _estado_minimo(tmp_path)
    ext = tmp_path / "externo"
    ext.mkdir()
    db = ext / "meu-banco.db"
    _cria_db(db, "dado")
    monkeypatch.setenv("MUSE_RESPONSES_DB", str(db))
    assert mod.cmd_backup(state, tmp_path / "bk", "p5") == 0
    capsys.readouterr()
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    db.rename(ext / "meu-banco.db.bak")
    destino = tmp_path / "restaurado"
    assert mod.cmd_restore(zpath, destino, False) == 0
    saida = _primeiro_json(capsys.readouterr().out)
    assert saida["externos"][0]["arquivo"] == "meu-banco.db"
    assert saida["externos"][0]["papel"] == "MUSE_RESPONSES_DB"
    assert "reapontar" in saida["instrucao_externos"]
    assert (destino / "meu-banco.db").is_file()
    assert not db.exists()  # origem nao e tocada
    destino2 = tmp_path / "restaurado2"
    assert mod.cmd_restore(
        zpath, destino2, False,
        restaurar_externos_na_origem=True) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert erro["ok"] is False and "--restaurar-externo" in erro["erro"]
    assert not db.exists() and not destino2.exists()
    assert mod.cmd_restore(
        zpath, destino2, False,
        restaurar_externos=[f"meu-banco.db={db}"],
        servico_parado=True) == 0
    saida = _primeiro_json(capsys.readouterr().out)
    assert saida["restaurados_na_origem"] == ["meu-banco.db"]
    assert db.is_file()
    con = sqlite3.connect(str(db))
    try:
        assert con.execute("SELECT v FROM t").fetchone()[0] == "dado"
    finally:
        con.close()


def test_p5_main_valueerror_vira_json_sem_traceback(tmp_path,
                                                    monkeypatch,
                                                    capsys):
    # P5.8: ValueError de ilegivel/contagem sai como JSON
    # {ok: false, erro} com exit != 0, nunca traceback
    mod = _carrega_script()
    state = _estado_minimo(tmp_path)
    (state / "responses_store.db").write_bytes(b"x")
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)

    def _ilegivel(_p):
        raise ValueError("ilegivel: responses_store.db: simulado")

    monkeypatch.setattr(mod, "_snapshot_db", _ilegivel)
    rc = mod.main(["--state-dir", str(state),
                   "--out", str(tmp_path / "bk")])
    assert rc != 0
    saida = _primeiro_json(capsys.readouterr().out)
    assert saida["ok"] is False
    assert "ilegivel" in saida["erro"]


# ---------- P7: limiar 200k e dedup dentro do state dir ----------

def test_p7_tabela_acima_limiar_200k_null_e_restore_aceita(
        tmp_path, monkeypatch):
    # Tabela > LIMIAR_CONTAGEM_LINHAS: sqlite_linhas vira null e a
    # tabela entra em row_counts_omitidas; tabela pequena segue com
    # contagem exata. No restore, null == null e aceito (cegueira
    # documentada: acima do limiar nao ha contagem exata dos dois
    # lados). Linhas reais (200001) porque o limiar e default de
    # funcao ligado na definicao — patch na constante nao alcanca
    # cmd_backup/cmd_restore.
    mod = _carrega_script()
    assert mod.LIMIAR_CONTAGEM_LINHAS == 200000
    state = _estado_minimo(tmp_path)
    con = sqlite3.connect(str(state / "responses_store.db"))
    try:
        con.execute("CREATE TABLE grande (n INTEGER)")
        con.execute("CREATE TABLE pequena (v TEXT)")
        con.execute(
            "WITH RECURSIVE seq(n) AS (SELECT 1 UNION ALL "
            "SELECT n + 1 FROM seq WHERE n < 200001) "
            "INSERT INTO grande SELECT n FROM seq")
        con.executemany("INSERT INTO pequena VALUES (?)",
                        [("a",), ("b",), ("c",)])
        con.commit()
    finally:
        con.close()
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    assert mod.cmd_backup(state, tmp_path / "bk", "p7") == 0
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    with zipfile.ZipFile(zpath) as zf:
        manifest = json.loads(zf.read("manifest.json"))
    assert manifest["sqlite_linhas"]["responses_store.db"] == {
        "grande": None, "pequena": 3}
    assert manifest["row_counts_omitidas"] == [
        "responses_store.db.grande"]
    assert mod.cmd_verify(zpath) == 0
    destino = tmp_path / "restaurado"
    assert mod.cmd_restore(zpath, destino, False) == 0
    conr = sqlite3.connect(str(destino / "responses_store.db"))
    try:
        assert conr.execute(
            "SELECT COUNT(*) FROM grande").fetchone()[0] == 200001
        assert conr.execute(
            "SELECT COUNT(*) FROM pequena").fetchone()[0] == 3
        assert conr.execute(
            "PRAGMA quick_check").fetchone()[0] == "ok"
    finally:
        conr.close()


def test_p7_dedup_externo_dentro_state_dir_e_extra_duplicado(
        tmp_path, monkeypatch, capsys):
    # A07: dedup por caminho resolvido nao apaga papeis. DB dentro do
    # state dir apontado por MUSE_RESPONSES_DB nao duplica bytes no zip,
    # mas preserva a associacao papel -> membro em externos; o mesmo
    # --extra-file 2x entra uma vez so, com um unico registro.
    mod = _carrega_script()
    state = _estado_minimo(tmp_path)
    _cria_db(state / "responses_store.db", "interno")
    ext = tmp_path / "externo"
    ext.mkdir()
    _cria_db(ext / "extra.db", "externo")
    monkeypatch.setenv("MUSE_RESPONSES_DB",
                       str(state / "responses_store.db"))
    assert mod.cmd_backup(state, tmp_path / "bk", "p7",
                          extras=[ext / "extra.db",
                                  ext / "extra.db"]) == 0
    saida = _primeiro_json(capsys.readouterr().out)
    assert saida["ok"] is True
    assert saida["avisos"] == []
    zpath = next((tmp_path / "bk").glob("muse-gateway-estado-*.zip"))
    with zipfile.ZipFile(zpath) as zf:
        nomes = zf.namelist()
        manifest = json.loads(zf.read("manifest.json"))
    assert nomes.count("responses_store.db") == 1
    assert nomes.count("extra.db") == 1
    assert not any(n.startswith("externo/") for n in nomes)
    assert manifest["externos"] == [{
        "arquivo": "extra.db",
        "origem": str((ext / "extra.db").resolve()),
        "papel": "extra_file",
        "modo": "sqlite_backup_api",
    }, {
        "arquivo": "responses_store.db",
        "origem": str((state / "responses_store.db").resolve()),
        "papel": "MUSE_RESPONSES_DB",
        "modo": "sqlite_backup_api",
    }]
    assert manifest["avisos"] == []
    destino = tmp_path / "restaurado"
    assert mod.cmd_restore(zpath, destino, False) == 0
    for nome, valor in (("responses_store.db", "interno"),
                        ("extra.db", "externo")):
        con = sqlite3.connect(str(destino / nome))
        try:
            assert con.execute(
                "SELECT v FROM t").fetchone()[0] == valor
        finally:
            con.close()


# Limite registrado: falhas recuperaveis sao ensaiadas; queda abrupta/energia
# desligada entre syscalls nao e simulada (sem fsync do diario) e pode exigir
# recuperacao operacional pelo journal/.restore-original-* preservados.
def _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch):
    """ZIP sintetico com tres arquivos para ensaiar publicacao.

    Hermético: remove MUSE_RESPONSES_DB herdado do conftest — quando
    testes anteriores do MESMO processo criam esse db no temp, o
    backup o incluiria como externo e o restore publicaria arquivos
    alem dos tres sinteticos (isolamento de ordem, achado do conjunto
    exigido em 22/12)."""
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    state = tmp_path / "estado"
    state.mkdir(exist_ok=True)
    for name in ("a.txt", "b.txt", "c.txt"):
        (state / name).write_bytes(("novo-" + name).encode())
    out = tmp_path / "bk"
    assert mod.cmd_backup(state, out, "falha") == 0
    capsys.readouterr()
    return next(out.glob("*.zip"))


def test_colisao_mesmo_segundo_preserva_ambas_versoes(tmp_path, monkeypatch, capsys):
    """Mesmo segundo+label: dois ZIPs distintos, cada um com sua versao.

    Relogio fixado em 2026-12-22 12:34:56; dado.txt muda entre os backups.
    O sufixo e deterministico (-1, -2, ...) e o primeiro nome nao e
    sobrescrito. Limite: publicacao por hardlink exclusivo no mesmo
    diretorio/volume; queda abrupta entre syscalls pode deixar temporario
    orfao, nunca um nome final apontando para ZIP parcial.
    """
    mod = _carrega_script()
    real_datetime = mod._dt.datetime

    class Relogio(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime(2026, 12, 22, 12, 34, 56, tzinfo=tz)

    monkeypatch.setattr(mod._dt, "datetime", Relogio)
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    state = tmp_path / "estado"
    state.mkdir()
    out = tmp_path / "bk"
    base_nome = "muse-gateway-estado-20261222-123456-igual"
    resultados = []
    for version in (b"primeiro", b"segundo"):
        (state / "dado.txt").write_bytes(version)
        assert mod.cmd_backup(state, out, "igual") == 0
        result = _primeiro_json(capsys.readouterr().out)
        assert (out / result["zip"]).exists()
        resultados.append((result["zip"], version))
    nomes = [nome for nome, _ in resultados]
    assert len(set(nomes)) == 2
    assert nomes[0] == base_nome + ".zip"
    assert nomes[1] != nomes[0] and nomes[1].startswith(base_nome)
    assert sorted(p.name for p in out.iterdir()) == sorted(nomes)
    for index, (nome, version) in enumerate(resultados):
        zpath = out / nome
        assert mod.cmd_verify(zpath) == 0
        verificacao = _primeiro_json(capsys.readouterr().out)
        assert verificacao["ok"] is True
        assert verificacao["verificacao"] == "checksum_apenas"
        with zipfile.ZipFile(zpath) as zf:
            assert zf.read("dado.txt") == version
        destino = tmp_path / f"restore-{index}"
        assert mod.cmd_restore(zpath, destino, False) == 0
        capsys.readouterr()
        assert (destino / "dado.txt").read_bytes() == version


def test_colisao_concorrente_nao_sobrescreve(tmp_path, monkeypatch, capsys):
    """Concorrencia no mesmo segundo+label preserva o primeiro e os dois novos.

    Um backup previo (versao "primeiro") ja existe no diretorio; dois
    backups concorrentes de estados distintos publicam no mesmo out_dir,
    segundo e label. Os tres ZIPs sao distintos, verificaveis e restauram
    cada qual sua propria versao. Limite: exclusao mutua e por hardlink
    exclusivo no FS local (nao e lock distribuido); queda abrupta entre
    syscalls nao e simulada.
    """
    mod = _carrega_script()
    real_datetime = mod._dt.datetime

    class Relogio(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime(2026, 12, 22, 12, 34, 56, tzinfo=tz)

    monkeypatch.setattr(mod._dt, "datetime", Relogio)
    monkeypatch.delenv("MUSE_RESPONSES_DB", raising=False)
    out = tmp_path / "bk"
    estados = {}
    for nome, versao in (("primeiro", b"primeiro"),
                         ("concorrente-a", b"concorrente-a"),
                         ("concorrente-b", b"concorrente-b")):
        state = tmp_path / f"estado-{nome}"
        state.mkdir()
        (state / "dado.txt").write_bytes(versao)
        estados[nome] = state
    assert mod.cmd_backup(estados["primeiro"], out, "igual") == 0
    capsys.readouterr()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(
            lambda chave: mod.cmd_backup(estados[chave], out, "igual"),
            ("concorrente-a", "concorrente-b")))
    capsys.readouterr()
    assert results == [0, 0]
    zips = sorted(out.glob("*.zip"))
    assert len(zips) == 3
    assert len({z.name for z in zips}) == 3
    versoes = []
    for i, zpath in enumerate(zips):
        assert mod.cmd_verify(zpath) == 0
        capsys.readouterr()
        with zipfile.ZipFile(zpath) as zf:
            versoes.append(zf.read("dado.txt"))
        destino = tmp_path / f"concorrente-{i}"
        assert mod.cmd_restore(zpath, destino, False) == 0
        capsys.readouterr()
        assert (destino / "dado.txt").read_bytes() == versoes[-1]
    assert sorted(versoes) == [
        b"concorrente-a", b"concorrente-b", b"primeiro"]


def test_falha_segundo_movimento_destino_novo_retry_limpo(
        tmp_path, monkeypatch, capsys):
    """Falha na publicacao de destino NOVO: sem residuos e retry sem --force.

    Regressao do cenario antigo (OSError no segundo movimento deixava um
    arquivo no destino e o staging). A publicacao nova e UM rename atomico
    do diretorio validado; a falha e injetada nessa nova fronteira
    (_rename_sem_substituir staging -> destino) e o teste prova que ela
    foi atingida.
    Limite: queda abrupta/energia entre syscalls nao e simulada; o rename
    atomico evita estado parcial, sem prometer durabilidade sem fsync.
    """
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original = mod._rename_sem_substituir
    chamadas = []

    def falhar_rename(src, dst):
        if Path(dst) == destino:
            chamadas.append((Path(src), Path(dst)))
            raise OSError("falha de publicacao simulada")
        return original(src, dst)

    monkeypatch.setattr(mod, "_rename_sem_substituir", falhar_rename)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(chamadas) == 1, "fronteira de publicacao nao foi atingida"
    assert chamadas[0][0].name.startswith(".restore-staging-")
    assert chamadas[0][1] == destino
    assert erro["ok"] is False and "falha de publicacao simulada" in erro["erro"]
    assert erro["modo_publicacao"] == "rename_atomico"
    assert erro["estado_publicacao"] == "revertido"
    assert erro["arquivos_publicados"] == []
    assert erro["limpeza"] == "ok"
    assert erro["originais_preservados"] == []
    assert not destino.exists()
    assert not list(tmp_path.rglob(".restore-*"))
    monkeypatch.setattr(mod, "_rename_sem_substituir", original)
    assert mod.cmd_restore(zpath, destino, False) == 0
    capsys.readouterr()
    assert sorted(p.name for p in destino.iterdir()) == [
        "a.txt", "b.txt", "c.txt"]
    for name in ("a.txt", "b.txt", "c.txt"):
        assert (destino / name).read_bytes() == ("novo-" + name).encode()


def test_falha_segundo_movimento_force_preserva_originais(
        tmp_path, monkeypatch, capsys):
    """--force + falha na segunda substituicao: originais voltam byte a byte.

    Destino existente com a.txt/b.txt/c.txt originais e alheio.txt;
    publicacao substitui a.txt, falha em b.txt e o rollback reverte.
    Originais restaurados byte a byte, alheio preservado, sem temporarios
    soltos e retry com --force funciona. Limite: rollback arquivo a arquivo
    por rename no mesmo volume nao e transacao atomica do conjunto nem
    sobrevive a queda abrupta/energia sem fsync do diario.
    """
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "existente"
    destino.mkdir()
    originais = {"a.txt": b"\x00original-A", "b.txt": b"\xfforiginal-B",
                 "c.txt": b"\x01original-C", "alheio.txt": b"intocado"}
    for name, data in originais.items():
        (destino / name).write_bytes(data)
    original = mod.os.replace
    publicacoes = []

    def falhar_segundo(src, dst):
        if ".restore-staging-" in str(src) and str(dst).startswith(str(destino)):
            publicacoes.append((src, dst))
            if len(publicacoes) == 2:
                raise OSError("segundo movimento simulado")
        return original(src, dst)

    monkeypatch.setattr(mod.os, "replace", falhar_segundo)
    assert mod.cmd_restore(zpath, destino, True) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(publicacoes) == 2, "segundo movimento nao foi atingido"
    assert Path(publicacoes[1][1]) == destino / "b.txt"
    assert erro["ok"] is False and "segundo movimento simulado" in erro["erro"]
    assert erro["modo_publicacao"] == "rollback_arquivo_a_arquivo"
    assert erro["estado_publicacao"] == "revertido", erro
    assert erro["arquivos_publicados"] == []
    assert erro["alvos_nao_revertidos"] == []
    assert erro["limpeza"] == "ok"
    assert erro["originais_preservados"] == []
    assert {name: (destino / name).read_bytes() for name in originais} == originais
    assert not list(tmp_path.rglob(".restore-*"))
    monkeypatch.setattr(mod.os, "replace", original)
    assert mod.cmd_restore(zpath, destino, True) == 0
    capsys.readouterr()
    assert {name: (destino / name).read_bytes()
            for name in ("a.txt", "b.txt", "c.txt")} == {
        name: ("novo-" + name).encode() for name in ("a.txt", "b.txt", "c.txt")}
    assert (destino / "alheio.txt").read_bytes() == b"intocado"
    assert not list(tmp_path.rglob(".restore-*"))


def test_falha_publicacao_force_rollback_falha_preserva_recuperacao(
        tmp_path, monkeypatch, capsys):
    """--force com falha de publicacao E de rollback: estado parcial explicito.

    Se a reversao de a.txt falhar, a copia .restore-original-* e o journal
    ficam preservados; a saida declara estado_publicacao=parcial,
    alvos_nao_revertidos, erro_rollback, journal_recuperacao e
    originais_preservados com os bytes originais. Exit 1, JSON estruturado,
    sem staging solto; b.txt/c.txt originais e alheio.txt intactos.
    Limite: recuperacao e manual pelo journal/copia; queda abrupta durante
    a propria recuperacao nao e simulada (sem fsync).
    """
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "existente"
    destino.mkdir()
    originais = {"a.txt": b"\x00original-A", "b.txt": b"\xfforiginal-B",
                 "c.txt": b"\x01original-C", "alheio.txt": b"intocado"}
    for name, data in originais.items():
        (destino / name).write_bytes(data)
    original = mod.os.replace
    publicacoes = []
    rollbacks = []

    def falhar_publicacao_e_rollback(src, dst):
        src_p, dst_p = Path(src), Path(dst)
        if any(p.startswith(".restore-staging-") for p in src_p.parts) \
                and dst_p.parent == destino:
            publicacoes.append((src_p, dst_p))
            if len(publicacoes) == 2:
                raise OSError("segundo movimento simulado")
        if src_p.name.startswith(".restore-original-") \
                and dst_p == destino / "a.txt":
            rollbacks.append((src_p, dst_p))
            raise OSError("falha de rollback simulada")
        return original(src, dst)

    monkeypatch.setattr(mod.os, "replace", falhar_publicacao_e_rollback)
    assert mod.cmd_restore(zpath, destino, True) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(publicacoes) == 2 and len(rollbacks) == 1
    assert erro["ok"] is False and "segundo movimento simulado" in erro["erro"]
    assert erro["estado_publicacao"] == "parcial"
    assert erro["erro_rollback"] and "a.txt" in erro["erro_rollback"][0]
    assert [Path(p) for p in erro["alvos_nao_revertidos"]] == [
        destino / "a.txt"]
    assert erro["limpeza"] == "preservada_para_recuperacao"
    assert erro["arquivos_publicados"] == ["a.txt"]
    journal = Path(erro["journal_recuperacao"])
    assert journal.is_dir()
    assert json.loads((journal / "recuperacao.json").read_text(
        encoding="utf-8"))
    preservados = erro["originais_preservados"]
    assert len(preservados) == 1
    assert Path(preservados[0]["destino"]) == destino / "a.txt"
    saved = Path(preservados[0]["backup"])
    assert saved.read_bytes() == originais["a.txt"]
    assert (destino / "b.txt").read_bytes() == originais["b.txt"]
    assert (destino / "c.txt").read_bytes() == originais["c.txt"]
    assert (destino / "alheio.txt").read_bytes() == originais["alheio.txt"]
    assert not list(tmp_path.rglob(".restore-staging-*"))
    # recuperacao manual apenas do sandbox sintetico: devolve copia e journal
    original(saved, destino / "a.txt")
    shutil.rmtree(journal)


def _bytes_tres(destino):
    return {name: (destino / name).read_bytes()
            for name in ("a.txt", "b.txt", "c.txt")}


def _esperado_tres():
    return {name: ("novo-" + name).encode()
            for name in ("a.txt", "b.txt", "c.txt")}


def test_interrupcao_antes_rename_destino_novo_retry_sem_force(
        tmp_path, monkeypatch, capsys):
    """F4: KeyboardInterrupt antes do rename nao publica nem deixa residuo."""
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original = mod._rename_sem_substituir
    chamadas = []

    def interromper_antes(src, dst):
        if Path(dst) == destino:
            chamadas.append((Path(src), Path(dst)))
            raise KeyboardInterrupt("interrupcao antes do rename")
        return original(src, dst)

    monkeypatch.setattr(mod, "_rename_sem_substituir", interromper_antes)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(chamadas) == 1
    assert chamadas[0][0].name.startswith(".restore-staging-")
    assert erro["estado_publicacao"] == "revertido", erro
    assert erro["arquivos_publicados"] == []
    assert erro["limpeza"] == "ok"
    assert not destino.exists()
    assert not list(tmp_path.rglob(".restore-*"))
    monkeypatch.setattr(mod, "_rename_sem_substituir", original)
    assert mod.cmd_restore(zpath, destino, False) == 0
    capsys.readouterr()
    assert _bytes_tres(destino) == _esperado_tres()


def test_interrupcao_depois_rename_destino_novo_reverte_e_retry(
        tmp_path, monkeypatch, capsys):
    """F4: sinal apos o syscall de rename ainda reverte a arvore publicada.

    O wrapper executa o rename real e so entao levanta KeyboardInterrupt,
    reproduzindo a janela entre efetivar a publicacao e registrar uma flag
    em memoria. O rollback precisa reconhecer a identidade conhecida,
    deixar o alvo novo ausente e permitir retry sem --force.
    """
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original = mod._rename_sem_substituir
    chamadas = []

    def interromper_depois(src, dst):
        if Path(dst) == destino:
            chamadas.append((Path(src), Path(dst)))
            original(src, dst)
            raise KeyboardInterrupt("interrupcao depois do rename")
        return original(src, dst)

    monkeypatch.setattr(mod, "_rename_sem_substituir", interromper_depois)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(chamadas) == 1
    assert erro["estado_publicacao"] == "revertido", erro
    assert erro["arquivos_publicados"] == []
    assert erro["alvos_nao_revertidos"] == []
    assert erro["limpeza"] == "ok"
    assert not destino.exists()
    assert not list(tmp_path.rglob(".restore-*"))
    monkeypatch.setattr(mod, "_rename_sem_substituir", original)
    assert mod.cmd_restore(zpath, destino, False) == 0
    capsys.readouterr()
    assert _bytes_tres(destino) == _esperado_tres()
    assert not list(tmp_path.rglob(".restore-*"))


def test_rollback_rename_falha_preserva_publicado_e_journal(
        tmp_path, monkeypatch, capsys):
    """F4: rename reverso falho declara parcial e preserva recuperacao."""
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original = mod._rename_sem_substituir
    reversos = []

    def publicar_interromper_e_falhar_reverso(src, dst):
        src_p, dst_p = Path(src), Path(dst)
        if dst_p == destino:
            original(src, dst)
            raise KeyboardInterrupt("interrupcao depois do rename")
        if src_p == destino and dst_p.name.startswith(".restore-staging-"):
            reversos.append((src_p, dst_p))
            raise OSError("rename reverso simulado")
        return original(src, dst)

    monkeypatch.setattr(
        mod, "_rename_sem_substituir",
        publicar_interromper_e_falhar_reverso)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(reversos) == 1
    assert erro["estado_publicacao"] == "parcial", erro
    assert erro["arquivos_publicados"] == ["a.txt", "b.txt", "c.txt"]
    assert [Path(p) for p in erro["alvos_nao_revertidos"]] == [destino]
    assert erro["erro_rollback"]
    assert erro["limpeza"] == "preservada_para_recuperacao"
    assert _bytes_tres(destino) == _esperado_tres()
    journal = Path(erro["journal_recuperacao"])
    intencao = json.loads((journal / "publicacao-principal.json").read_text(
        encoding="utf-8"))
    assert Path(intencao["destino"]) == destino
    assert Path(intencao["staging"]) == reversos[0][1]
    assert intencao["identidade_staging"][1]
    assert not list(tmp_path.glob(".restore-staging-*"))
    shutil.rmtree(destino)
    shutil.rmtree(journal)


def test_colisao_destino_alheio_nao_apaga_arvore(tmp_path, monkeypatch, capsys):
    """F4: destino alheio que aparece na publicacao e preservado."""
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original = mod._rename_sem_substituir

    def criar_alheio_e_colidir(src, dst):
        if Path(dst) == destino:
            destino.mkdir()
            (destino / "alheio.txt").write_bytes(b"arvore-alheia")
            return original(src, dst)
        return original(src, dst)

    monkeypatch.setattr(mod, "_rename_sem_substituir", criar_alheio_e_colidir)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert erro["estado_publicacao"] == "parcial", erro
    assert erro["arquivos_publicados"] == []
    assert [Path(p) for p in erro["alvos_nao_revertidos"]] == [destino]
    assert (destino / "alheio.txt").read_bytes() == b"arvore-alheia"
    assert not (destino / "a.txt").exists()
    journal = Path(erro["journal_recuperacao"])
    assert journal.is_dir()
    # Parcial principal preserva tambem o staging conhecido inteiro:
    # e material de recuperacao, com caminho real reportado.
    staging = Path(erro["staging_recuperacao"])
    assert list(tmp_path.glob(".restore-staging-*")) == [staging]
    assert _bytes_tres(staging) == _esperado_tres()
    assert erro["limpeza"] == "preservada_para_recuperacao"
    shutil.rmtree(destino)
    shutil.rmtree(staging)
    shutil.rmtree(journal)


def test_colisao_staging_no_rollback_nao_apaga_alheio(
        tmp_path, monkeypatch, capsys):
    """F4: staging recriado por terceiro bloqueia reverso sem ser apagado."""
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original = mod._rename_sem_substituir
    staging_alheio = []

    def publicar_e_recriar_staging(src, dst):
        if Path(dst) == destino:
            original(src, dst)
            Path(src).mkdir()
            (Path(src) / "alheio.txt").write_bytes(b"staging-alheio")
            staging_alheio.append(Path(src))
            raise KeyboardInterrupt("interrupcao depois do rename")
        return original(src, dst)

    monkeypatch.setattr(mod, "_rename_sem_substituir", publicar_e_recriar_staging)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(staging_alheio) == 1
    assert erro["estado_publicacao"] == "parcial", erro
    assert erro["arquivos_publicados"] == ["a.txt", "b.txt", "c.txt"]
    assert [Path(p) for p in erro["alvos_nao_revertidos"]] == [destino]
    assert _bytes_tres(destino) == _esperado_tres()
    assert (staging_alheio[0] / "alheio.txt").read_bytes() == b"staging-alheio"
    assert Path(erro["staging_recuperacao"]) == staging_alheio[0]
    journal = Path(erro["journal_recuperacao"])
    assert journal.is_dir()
    shutil.rmtree(destino)
    shutil.rmtree(staging_alheio[0])
    shutil.rmtree(journal)


def test_destino_substituido_apos_rename_eh_parcial_sem_apagar_alheio(
        tmp_path, monkeypatch, capsys):
    """F4: identidade desconhecida no destino nao e revertida nem apagada."""
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    deslocada = tmp_path / "arvore-conhecida-deslocada"
    original = mod._rename_sem_substituir
    identidade_conhecida = []

    def publicar_substituir_e_interromper(src, dst):
        if Path(dst) == destino:
            original(src, dst)
            st = destino.stat()
            identidade_conhecida.append((st.st_dev, st.st_ino))
            # Desloca (nao apaga) a arvore conhecida: impede reciclagem
            # imediata de inode no Linux e mantem os bytes conferiveis.
            original(destino, deslocada)
            destino.mkdir()
            (destino / "alheio.txt").write_bytes(b"substituido")
            raise KeyboardInterrupt("interrupcao depois do rename")
        return original(src, dst)

    monkeypatch.setattr(mod, "_rename_sem_substituir", publicar_substituir_e_interromper)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert erro["estado_publicacao"] == "parcial", erro
    assert erro["arquivos_publicados"] == []
    assert [Path(p) for p in erro["alvos_nao_revertidos"]] == [destino]
    assert (destino / "alheio.txt").read_bytes() == b"substituido"
    st_deslocada = deslocada.stat()
    assert (st_deslocada.st_dev, st_deslocada.st_ino) == identidade_conhecida[0]
    st_alheia = destino.stat()
    assert (st_alheia.st_dev, st_alheia.st_ino) != identidade_conhecida[0]
    assert _bytes_tres(deslocada) == _esperado_tres()
    assert "staging_recuperacao" not in erro
    journal = Path(erro["journal_recuperacao"])
    assert journal.is_dir()
    shutil.rmtree(destino)
    shutil.rmtree(deslocada)
    shutil.rmtree(journal)


def test_destino_existente_controle_sem_rename_principal(
        tmp_path, monkeypatch, capsys):
    """Controle F4: destino existente nao usa o rename do conjunto."""
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "existente"
    destino.mkdir()
    (destino / "alheio.txt").write_bytes(b"intocado")
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert "nao vazio" in erro["erro"]
    assert (destino / "alheio.txt").read_bytes() == b"intocado"
    assert mod.cmd_restore(zpath, destino, True) == 0
    saida = _primeiro_json(capsys.readouterr().out)
    assert saida["modo_publicacao"] == "rollback_arquivo_a_arquivo"
    assert _bytes_tres(destino) == _esperado_tres()
    assert (destino / "alheio.txt").read_bytes() == b"intocado"
    assert not list(tmp_path.rglob(".restore-*"))


def test_interrupcao_apos_rename_reverso_revertido_e_retry(
        tmp_path, monkeypatch, capsys):
    """F4: sinal apos o rename REVERSO efetivar nao vira parcial falso."""
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original = mod._rename_sem_substituir
    chamadas = []

    def interromper_nos_dois_renames(src, dst):
        src_p, dst_p = Path(src), Path(dst)
        if dst_p == destino or src_p == destino:
            chamadas.append((src_p, dst_p))
            original(src, dst)
            raise KeyboardInterrupt("interrupcao apos rename efetivado")
        return original(src, dst)

    monkeypatch.setattr(mod, "_rename_sem_substituir", interromper_nos_dois_renames)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(chamadas) == 2
    assert chamadas[1][0] == destino
    assert chamadas[1][1].name.startswith(".restore-staging-")
    assert erro["estado_publicacao"] == "revertido", erro
    assert erro["arquivos_publicados"] == []
    assert erro["alvos_nao_revertidos"] == []
    assert erro["limpeza"] == "ok"
    assert not destino.exists()
    assert not list(tmp_path.rglob(".restore-*"))
    monkeypatch.setattr(mod, "_rename_sem_substituir", original)
    assert mod.cmd_restore(zpath, destino, False) == 0
    capsys.readouterr()
    assert _bytes_tres(destino) == _esperado_tres()
    assert not list(tmp_path.rglob(".restore-*"))


def test_identidade_indisponivel_preserva_residuos_e_falha(
        tmp_path, monkeypatch, capsys):
    """F4: st_ino=0 nas raizes temporarias nunca autoriza apagar/mover.

    A injecao vale so para os roots .restore-staging-*/.restore-journal-*
    sob tmp_path. Sem identidade provavel, a publicacao principal e
    recusada antes do rename e antes de gravar publicacao-principal.json
    (por isso esse arquivo falta no journal); staging com os bytes e o
    journal ficam preservados, reportados e com rc=1, nunca ok=true.
    """
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    real_lstat = mod.os.lstat

    def lstat_sem_identidade(path, *args, **kwargs):
        st = real_lstat(path, *args, **kwargs)
        p = Path(path)
        if p.parent == tmp_path and p.name.startswith(
                (".restore-staging-", ".restore-journal-")):
            copia = {nome: getattr(st, nome) for nome in (
                "st_mode", "st_dev", "st_nlink", "st_uid", "st_gid",
                "st_size", "st_atime", "st_mtime", "st_ctime")}
            copia["st_ino"] = 0
            copia["st_file_attributes"] = getattr(
                st, "st_file_attributes", 0)
            return type("StatSemIdentidade", (), copia)()
        return st

    monkeypatch.setattr(mod.os, "lstat", lstat_sem_identidade)
    rc = mod.cmd_restore(zpath, destino, False)
    monkeypatch.setattr(mod.os, "lstat", real_lstat)
    erro = _primeiro_json(capsys.readouterr().out)
    assert rc != 0 and erro["ok"] is False
    assert erro["estado_publicacao"] == "parcial", erro
    assert erro["arquivos_publicados"] == []
    assert [Path(p) for p in erro["alvos_nao_revertidos"]] == [destino]
    assert erro["erro_limpeza"]
    assert not destino.exists()
    staging = Path(erro["staging_recuperacao"])
    journal = Path(erro["journal_recuperacao"])
    assert list(tmp_path.glob(".restore-staging-*")) == [staging]
    assert list(tmp_path.glob(".restore-journal-*")) == [journal]
    assert _bytes_tres(staging) == _esperado_tres()
    assert not (journal / "publicacao-principal.json").exists()
    shutil.rmtree(staging)
    shutil.rmtree(journal)


def test_destino_reparse_mesma_identidade_nao_reverte(
        tmp_path, monkeypatch, capsys):
    """F4: identidade igual mas reparse/junction nao autoriza rename reverso.

    Simula, so no root do destino apos a publicacao, o atributo Windows
    de reparse point mantendo (st_dev, st_ino) e o modo de diretorio:
    o rollback deve declarar parcial sem mover a arvore.
    """
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original_rename = mod._rename_sem_substituir
    real_lstat = mod.os.lstat
    publicado = []
    reversos = []

    def publicar_e_interromper(src, dst):
        if Path(dst) == destino:
            original_rename(src, dst)
            publicado.append(True)
            raise KeyboardInterrupt("interrupcao depois do rename")
        if Path(src) == destino:
            reversos.append((Path(src), Path(dst)))
        return original_rename(src, dst)

    def lstat_reparse_no_destino(path, *args, **kwargs):
        st = real_lstat(path, *args, **kwargs)
        if publicado and Path(path) == destino:
            copia = {nome: getattr(st, nome) for nome in (
                "st_mode", "st_ino", "st_dev", "st_nlink", "st_uid",
                "st_gid", "st_size", "st_atime", "st_mtime", "st_ctime")}
            copia["st_file_attributes"] = (
                getattr(st, "st_file_attributes", 0) | 0x400)
            return type("StatReparse", (), copia)()
        return st

    monkeypatch.setattr(mod, "_rename_sem_substituir", publicar_e_interromper)
    monkeypatch.setattr(mod.os, "lstat", lstat_reparse_no_destino)
    rc = mod.cmd_restore(zpath, destino, False)
    monkeypatch.setattr(mod.os, "lstat", real_lstat)
    monkeypatch.setattr(mod, "_rename_sem_substituir", original_rename)
    erro = _primeiro_json(capsys.readouterr().out)
    assert rc == 1 and erro["ok"] is False
    assert reversos == []
    assert erro["estado_publicacao"] == "parcial", erro
    assert erro["arquivos_publicados"] == ["a.txt", "b.txt", "c.txt"]
    assert [Path(p) for p in erro["alvos_nao_revertidos"]] == [destino]
    assert erro["erro_rollback"]
    assert _bytes_tres(destino) == _esperado_tres()
    assert "staging_recuperacao" not in erro
    journal = Path(erro["journal_recuperacao"])
    assert journal.is_dir()
    shutil.rmtree(destino)
    shutil.rmtree(journal)


def test_diretorio_vazio_alheio_na_publicacao_nao_e_substituido(
        tmp_path, monkeypatch, capsys):
    """F4/Linux: destino vazio alheio criado na primitiva nao e substituido.

    O diretorio vazio nasce dentro do wrapper do helper, imediatamente
    antes de chamar a primitiva real. No Linux, os.rename comum poderia
    substituir esse destino vazio; _rename_sem_substituir precisa falhar
    preservando a identidade alheia e o staging conhecido.
    """
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original = mod._rename_sem_substituir
    chamadas = []
    identidade_alheia = []

    def criar_vazio_e_chamar_primitiva(src, dst):
        if Path(dst) == destino and not identidade_alheia:
            chamadas.append((Path(src), Path(dst)))
            destino.mkdir()
            st = destino.stat()
            identidade_alheia.append((st.st_dev, st.st_ino))
            return original(src, dst)
        return original(src, dst)

    monkeypatch.setattr(
        mod, "_rename_sem_substituir", criar_vazio_e_chamar_primitiva)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(chamadas) == 1
    assert chamadas[0][0].name.startswith(".restore-staging-")
    assert chamadas[0][1] == destino
    assert erro["estado_publicacao"] == "parcial", erro
    assert erro["arquivos_publicados"] == []
    assert [Path(p) for p in erro["alvos_nao_revertidos"]] == [destino]
    st = destino.stat()
    assert (st.st_dev, st.st_ino) == identidade_alheia[0]
    assert list(destino.iterdir()) == []
    staging = Path(erro["staging_recuperacao"])
    assert _bytes_tres(staging) == _esperado_tres()
    journal = Path(erro["journal_recuperacao"])
    assert journal.is_dir()
    shutil.rmtree(destino)
    shutil.rmtree(staging)
    shutil.rmtree(journal)


def test_diretorio_vazio_alheio_no_reverso_nao_e_substituido(
        tmp_path, monkeypatch, capsys):
    """F4/Linux: staging vazio alheio criado na primitiva reversa fica.

    A publicacao real e interrompida; no rollback, o caminho staging
    vazio nasce dentro do wrapper imediatamente antes da primitiva
    reversa. Ela precisa falhar sem substituir a identidade alheia,
    preservando destino publicado, staging vazio e journal.
    """
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original = mod._rename_sem_substituir
    reversos = []
    identidade_alheia = []

    def publicar_interromper_e_criar_vazio_no_reverso(src, dst):
        src_p, dst_p = Path(src), Path(dst)
        if dst_p == destino:
            original(src, dst)
            raise KeyboardInterrupt("interrupcao depois do rename")
        if src_p == destino and dst_p.name.startswith(".restore-staging-"):
            reversos.append((src_p, dst_p))
            dst_p.mkdir()
            st = dst_p.stat()
            identidade_alheia.append((st.st_dev, st.st_ino))
            return original(src, dst)
        return original(src, dst)

    monkeypatch.setattr(
        mod, "_rename_sem_substituir",
        publicar_interromper_e_criar_vazio_no_reverso)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(reversos) == 1
    assert erro["estado_publicacao"] == "parcial", erro
    assert erro["arquivos_publicados"] == ["a.txt", "b.txt", "c.txt"]
    assert [Path(p) for p in erro["alvos_nao_revertidos"]] == [destino]
    assert _bytes_tres(destino) == _esperado_tres()
    staging = Path(erro["staging_recuperacao"])
    assert staging == reversos[0][1]
    st = staging.stat()
    assert (st.st_dev, st.st_ino) == identidade_alheia[0]
    assert list(staging.iterdir()) == []
    journal = Path(erro["journal_recuperacao"])
    assert journal.is_dir()
    shutil.rmtree(destino)
    shutil.rmtree(staging)
    shutil.rmtree(journal)


def _instalar_fake_ctypes(monkeypatch, mod, *, platform="linux",
                          symbol="renameat2", result=0, errno_value=0,
                          cdll_error=None, symbol_present=True):
    """Fake ctypes para exercitar Linux/macOS sem executar libc local."""
    records = {"cdll": [], "calls": [], "set_errno": []}
    state = {"errno": 0}

    class FakeFunction:
        def __init__(self):
            self.argtypes = None
            self.restype = None

        def __call__(self, *args):
            records["calls"].append(args)
            state["errno"] = errno_value
            return result

    function = FakeFunction()
    library = types.SimpleNamespace()
    if symbol_present:
        setattr(library, symbol, function)
    records["function"] = function

    def fake_cdll(name, use_errno=False):
        records["cdll"].append((name, use_errno))
        if cdll_error is not None:
            raise cdll_error
        return library

    def fake_set_errno(value):
        records["set_errno"].append(value)
        state["errno"] = value
        return value

    fake_ctypes = types.SimpleNamespace(
        CDLL=fake_cdll,
        c_int="c_int",
        c_char_p="c_char_p",
        c_uint="c_uint",
        set_errno=fake_set_errno,
        get_errno=lambda: state["errno"],
    )
    monkeypatch.setattr(mod.os, "name", "posix")
    monkeypatch.setattr(mod.sys, "platform", platform)
    monkeypatch.setitem(sys.modules, "ctypes", fake_ctypes)

    def forbidden_os_rename(*args, **kwargs):
        raise AssertionError("fallback os.rename POSIX proibido")

    monkeypatch.setattr(mod.os, "rename", forbidden_os_rename)
    return records


def test_rename_sem_substituir_linux_usa_renameat2_noreplace(
        tmp_path, monkeypatch):
    mod = _carrega_script()
    records = _instalar_fake_ctypes(monkeypatch, mod)
    src = tmp_path / "staging"
    dst = tmp_path / "destino"
    mod._rename_sem_substituir(src, dst)
    assert records["cdll"] == [("libc.so.6", True)]
    assert records["set_errno"] == [0]
    assert records["calls"] == [(
        -100, mod.os.fsencode(src), -100, mod.os.fsencode(dst), 1)]
    assert records["function"].argtypes == [
        "c_int", "c_char_p", "c_int", "c_char_p", "c_uint"]
    assert records["function"].restype == "c_int"


def test_rename_sem_substituir_linux_errno_vira_oserror(
        tmp_path, monkeypatch):
    mod = _carrega_script()
    records = _instalar_fake_ctypes(
        monkeypatch, mod, result=-1, errno_value=errno.EEXIST)
    with pytest.raises(OSError) as excinfo:
        mod._rename_sem_substituir(tmp_path / "staging", tmp_path / "destino")
    assert excinfo.value.errno == errno.EEXIST
    assert records["calls"][0][0] == -100
    assert records["calls"][0][2] == -100
    assert records["calls"][0][4] == 1


def test_rename_sem_substituir_linux_sem_primitiva_falha_fechado(
        tmp_path, monkeypatch):
    mod = _carrega_script()
    for kwargs in (
            {"symbol_present": False},
            {"cdll_error": OSError(errno.ENOSYS, "sem libc")},
            {"cdll_error": NotImplementedError("sem renameat2")}):
        records = _instalar_fake_ctypes(monkeypatch, mod, **kwargs)
        with pytest.raises(OSError) as excinfo:
            mod._rename_sem_substituir(
                tmp_path / "staging", tmp_path / "destino")
        assert excinfo.value.errno in (errno.ENOSYS, errno.ENOTSUP)
        assert records["calls"] == []
        if "cdll_error" in kwargs:
            assert records["cdll"] == [
                ("libc.so.6", True), (None, True)]


def test_rename_sem_substituir_darwin_usa_renamex_np_excl(
        tmp_path, monkeypatch):
    mod = _carrega_script()
    records = _instalar_fake_ctypes(
        monkeypatch, mod, platform="darwin", symbol="renamex_np")
    src = tmp_path / "staging"
    dst = tmp_path / "destino"
    mod._rename_sem_substituir(src, dst)
    assert records["cdll"] == [("libSystem.dylib", True)]
    assert records["calls"] == [(
        mod.os.fsencode(src), mod.os.fsencode(dst), 0x00000004)]
    assert records["function"].argtypes == ["c_char_p", "c_char_p", "c_uint"]
    assert records["function"].restype == "c_int"


def test_rename_sem_substituir_posix_sem_primitiva_falha_fechado(
        tmp_path, monkeypatch):
    mod = _carrega_script()
    _instalar_fake_ctypes(
        monkeypatch, mod, platform="freebsd13", symbol_present=False)
    with pytest.raises(OSError) as excinfo:
        mod._rename_sem_substituir(tmp_path / "staging", tmp_path / "destino")
    assert excinfo.value.errno == errno.ENOTSUP


def test_interrupcao_inspecao_rollback_parcial_preserva_residuos(
        tmp_path, monkeypatch, capsys):
    """F4: segundo sinal na inspecao do rollback declara parcial.

    Rename principal efetivado + KeyboardInterrupt; a inspecao inicial do
    rollback e interrompida uma vez. Nada pode escapar sem JSON: estado
    parcial, arquivos publicados reais, destino e journal preservados e
    reportados, sem tentar o rename reverso depois da interrupcao.
    """
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original_rename = mod._rename_sem_substituir
    real_lstat = mod.os.lstat
    publicado = []
    reversos = []

    def publicar_e_interromper(src, dst):
        if Path(dst) == destino:
            original_rename(src, dst)
            publicado.append(True)
            raise KeyboardInterrupt("interrupcao depois do rename")
        if Path(src) == destino:
            reversos.append((Path(src), Path(dst)))
        return original_rename(src, dst)

    def lstat_interrompe_inspecao(path, *args, **kwargs):
        if publicado and Path(path) == destino:
            publicado.clear()
            raise KeyboardInterrupt("interrupcao na inspecao do rollback")
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(mod, "_rename_sem_substituir", publicar_e_interromper)
    monkeypatch.setattr(mod.os, "lstat", lstat_interrompe_inspecao)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert reversos == []
    assert erro["ok"] is False
    assert erro["estado_publicacao"] == "parcial", erro
    assert erro["arquivos_publicados"] == ["a.txt", "b.txt", "c.txt"]
    assert [Path(p) for p in erro["alvos_nao_revertidos"]] == [destino]
    assert any("inspecao" in e and "KeyboardInterrupt" in e
               for e in erro["erro_rollback"]), erro
    assert erro["limpeza"] == "preservada_para_recuperacao"
    assert _bytes_tres(destino) == _esperado_tres()
    journal = Path(erro["journal_recuperacao"])
    assert (journal / "publicacao-principal.json").is_file()
    assert not list(tmp_path.glob(".restore-staging-*"))
    shutil.rmtree(destino)
    shutil.rmtree(journal)


def test_interrupcao_verificacao_rollback_parcial_preserva_staging(
        tmp_path, monkeypatch, capsys):
    """F4: sinal na verificacao pos-reverso nao apaga staging/journal.

    O rename reverso efetiva (destino ausente, staging com os bytes), mas
    a verificacao e interrompida uma vez: declara parcial e preserva
    staging e journal como recuperacao, em vez de limpar como revertido.
    """
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original_rename = mod._rename_sem_substituir
    real_lstat = mod.os.lstat
    staging_capturado = []
    verificar = []

    def publicar_interromper_e_reverter(src, dst):
        src_p, dst_p = Path(src), Path(dst)
        if dst_p == destino:
            original_rename(src, dst)
            raise KeyboardInterrupt("interrupcao depois do rename")
        if src_p == destino:
            staging_capturado.append(dst_p)
            original_rename(src, dst)
            verificar.append(True)
            return
        return original_rename(src, dst)

    def lstat_interrompe_verificacao(path, *args, **kwargs):
        if verificar and staging_capturado \
                and Path(path) == staging_capturado[0]:
            verificar.clear()
            raise KeyboardInterrupt("interrupcao na verificacao")
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(
        mod, "_rename_sem_substituir", publicar_interromper_e_reverter)
    monkeypatch.setattr(mod.os, "lstat", lstat_interrompe_verificacao)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert erro["ok"] is False
    assert erro["estado_publicacao"] == "parcial", erro
    assert erro["arquivos_publicados"] == []
    assert [Path(p) for p in erro["alvos_nao_revertidos"]] == [destino]
    assert any("verificacao" in e and "KeyboardInterrupt" in e
               for e in erro["erro_rollback"]), erro
    assert not destino.exists()
    staging = Path(erro["staging_recuperacao"])
    assert staging == staging_capturado[0]
    assert _bytes_tres(staging) == _esperado_tres()
    journal = Path(erro["journal_recuperacao"])
    assert (journal / "publicacao-principal.json").is_file()
    shutil.rmtree(staging)
    shutil.rmtree(journal)


@pytest.mark.parametrize("com_sentinela", [True, False])
def test_journal_substituido_na_intencao_nao_publica_nem_sobrescreve(
        tmp_path, monkeypatch, capsys, com_sentinela):
    """F4: journal trocado na escrita da intencao aborta sem publicar.

    A troca acontece na fronteira da criacao de publicacao-principal.json:
    com sentinela alheia, a criacao exclusiva falha sem sobrescrever; sem
    sentinela, a validacao pos-escrita detecta a identidade trocada. Nos
    dois casos o destino nao nasce, o journal alheio e o deslocado ficam
    preservados e o erro de limpeza e reportado.
    """
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "novo"
    original_open = mod.os.open
    trocado = []

    def open_trocando_journal(path, flags, mode=0o777, *args, **kwargs):
        if Path(path).name == "publicacao-principal.json" and not trocado:
            journal = Path(path).parent
            deslocado = journal.with_name(journal.name + "-deslocado")
            journal.rename(deslocado)
            journal.mkdir()
            if com_sentinela:
                (journal / "publicacao-principal.json").write_text(
                    "sentinela-alheia", encoding="utf-8")
            trocado.append((journal, deslocado))
        return original_open(path, flags, mode, *args, **kwargs)

    monkeypatch.setattr(mod.os, "open", open_trocando_journal)
    assert mod.cmd_restore(zpath, destino, False) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(trocado) == 1
    journal, deslocado = trocado[0]
    assert erro["ok"] is False
    assert erro["estado_publicacao"] == "revertido", erro
    assert erro["arquivos_publicados"] == []
    assert erro["limpeza"] == "falhou"
    assert erro["erro_limpeza"]
    assert not destino.exists()
    assert Path(erro["journal_recuperacao"]) == journal
    assert deslocado.is_dir()
    if com_sentinela:
        assert (journal / "publicacao-principal.json").read_text(
            encoding="utf-8") == "sentinela-alheia"
    else:
        assert "journal substituido" in erro["erro"]
        assert (journal / "publicacao-principal.json").is_file()
    assert not list(tmp_path.glob(".restore-staging-*"))
    shutil.rmtree(journal)
    shutil.rmtree(deslocado)


def test_journal_trocado_antes_open_atualizacao_nao_trunca_alheio(
        tmp_path, monkeypatch, capsys):
    """A prova do descritor precede truncamento, mesmo com pai trocado."""
    mod = _carrega_script()
    zpath = _backup_tres_arquivos(tmp_path, mod, capsys, monkeypatch)
    destino = tmp_path / "existente"
    destino.mkdir()
    anteriores = {nome: b"original-" + nome.encode()
                  for nome in _esperado_tres()}
    for nome, dados in anteriores.items():
        (destino / nome).write_bytes(dados)
    original_open = mod.os.open
    trocado = []

    def trocar_antes_open(path, flags, mode=0o777, *args, **kwargs):
        if (Path(path).name == "recuperacao.json"
                and not flags & mod.os.O_EXCL and not trocado):
            journal = Path(path).parent
            deslocado = journal.with_name(journal.name + "-deslocado")
            journal.rename(deslocado)
            journal.mkdir()
            (journal / "recuperacao.json").write_bytes(b"sentinela-alheia")
            trocado.append((journal, deslocado))
        return original_open(path, flags, mode, *args, **kwargs)

    monkeypatch.setattr(mod.os, "open", trocar_antes_open)
    assert mod.cmd_restore(zpath, destino, True) == 1
    erro = _primeiro_json(capsys.readouterr().out)
    assert len(trocado) == 1, "injecao deve atingir atualizacao do journal"
    journal, deslocado = trocado[0]
    assert erro["ok"] is False
    assert erro["estado_publicacao"] == "revertido", erro
    assert erro["arquivos_publicados"] == []
    assert _bytes_tres(destino) == anteriores
    assert (journal / "recuperacao.json").read_bytes() == b"sentinela-alheia"
    assert Path(erro["journal_recuperacao"]) == journal
    assert deslocado.is_dir()
    assert erro["erro_limpeza"]
