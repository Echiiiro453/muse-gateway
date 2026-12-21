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
