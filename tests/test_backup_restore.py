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

import json
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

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

    def escritor():
        # conexao propria da thread (sqlite: check_same_thread por
        # default — conexao criada em outra thread rejeita uso aqui)
        conw = sqlite3.connect(str(db))
        conw.execute("PRAGMA journal_mode=WAL")
        i = 0
        while not stop.is_set():
            conw.execute("INSERT INTO t (v) VALUES (?)", (f"linha-{i}",))
            conw.commit()
            i += 1
            time.sleep(0.001)
        conw.close()

    th = threading.Thread(target=escritor)
    th.start()
    time.sleep(0.08)  # acumula linhas antes do snapshot
    try:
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
    # -wal/-shm do externo raw entram no zip; restore lista externos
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
    assert mod.cmd_restore(zpath, destino, False) == 0
    saida = _primeiro_json(capsys.readouterr().out)
    assert saida["externos"] == [{
        "arquivo": "meu.db", "origem": str(db.resolve()),
        "papel": "MUSE_RESPONSES_DB", "modo": "raw"}]
    assert "reapontar" in saida["instrucao_externos"]
    assert (destino / "meu.db-wal").is_file()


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
    # P5.4: sem flag, externo fica no destino e a saida instrui o
    # reapontamento; com --restaurar-externos-na-origem, volta para
    # a origem registrada (nome fora do canonico incluido)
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
    assert not db.exists()  # sem flag: origem nao e tocada
    destino2 = tmp_path / "restaurado2"
    assert mod.cmd_restore(
        zpath, destino2, False,
        restaurar_externos_na_origem=True) == 0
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
    # Dedup por caminho resolvido (ja_incluidos/vistos_extras):
    # MUSE_RESPONSES_DB apontando para db JA dentro do state dir nao
    # duplica a entrada no zip nem vira externo; o mesmo --extra-file
    # passado 2x entra uma vez so, com um unico registro em externos.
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
