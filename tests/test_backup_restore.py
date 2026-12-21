"""P10: ensaio isolado de backup/restauracao (scripts/backup_state.py).

Roda o script em subprocesso contra um ESTADO SINTETICO (cookies fake,
db de respostas criado via ResponseStore real, ledger de tarefas
registrado via TaskLedger real com escrita incerta declarada). Nada
toca no estado real do servico nem em credenciais verdadeiras.

O que o ensaio prova (aceite do plano P10):
1. Restauracao em diretorio NOVO com checksums verificados;
2. Continuidade de previous_response_id com banco de teste;
3. Deteccao de operacao incerta (escrita incerta) apos restart com
   ledger de teste;
4. Backup adulterado (checksum divergente) e REJEITADO antes de
   extrair qualquer byte;
5. PRAGMA quick_check roda no db restaurado (sidecars viajam juntos).

Limites documentados no proprio script: memoria, conexoes WSS e
validade de cookies NAO voltam pelo ZIP.
"""

import json
import subprocess
import sys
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
