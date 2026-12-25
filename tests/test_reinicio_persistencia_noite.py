"""N12 - Reinicio REAL de processo com estado persistido isolado.

Diferente do soak in-process: cada fase roda em um subprocesso Python
próprio que importa ``server`` com MUSE_STATE_DIR/MUSE_MEDIA_CACHE_DIR
apontando para pastas temporárias exclusivas, grava estado sintético
(sessões, mapa de mídia, bytes de cache, journal) e encerra. Um segundo
processo reabre o MESMO diretório e exercita o boot de verdade
(``_journal_check_boot``, ``_load_sessions``, ``_media_map_load``).

Invariantes provados:
- desligamento limpo: sessões, mídia e bytes de cache sobrevivem ao
  reinício; sessão ociosa além do TTL expira com o operador real e não
  apaga a vizinha; órfão do journal é identificado; nenhum turno é
  reexecutado nem ferramenta disparada no boot (pending_invokes vazio);
- queda com linha parcial no fim do journal: a linha truncada é
  ignorada, o turno legítimo anterior permanece órfão visível e o boot
  não derruba o processo.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# Driver executado em subprocesso: recebe o modo como argv[1] e imprime
# uma linha "RESULTADO {json}" com o resumo da fase.
DRIVER = r'''
import hashlib, json, os, secrets, sys, time, uuid
from pathlib import Path

modo = sys.argv[1]
URL = "https://muse.invalid/lab/padrao.mp4"
BYTES_FIXTURE = bytes(range(256)) * 8  # determinístico, 2048 bytes

import server
estado = Path(os.environ["MUSE_STATE_DIR"])
resumo = {"modo": modo}

if modo == "configurar":
    agora = time.time()
    server.state["sessions"] = {
        "A": {"sid": "sess-a-lab", "inst": uuid.uuid4().hex,
              "created_at": agora, "last_used": agora},
        "B": {"sid": "sess-b-lab", "inst": uuid.uuid4().hex,
              "created_at": agora - 2701.0, "last_used": agora - 2701.0},
    }
    server._save_sessions()
    sha = server._media_sha(URL)
    token = secrets.token_urlsafe(18)
    server.state["media_map"] = {token: {"url": URL, "mime": "video/mp4",
                                         "sha": sha, "ts": agora}}
    server.state["media_persist"] = True
    server._media_map_save()
    cache = Path(os.environ["MUSE_MEDIA_CACHE_DIR"])
    cache.mkdir(parents=True, exist_ok=True)
    (cache / (sha + ".bin")).write_bytes(BYTES_FIXTURE)
    server._journal_append({"ev": "start", "id": "T1", "ts": agora,
                            "pck": "pck-lab-1", "session": "A",
                            "protocol": "chat"})
    resumo.update(sessoes=sorted(server.state["sessions"]),
                  journal_existe=server._journal_path().is_file())
elif modo == "configurar_truncado":
    server._journal_append({"ev": "start", "id": "T2", "ts": time.time(),
                            "pck": "pck-lab-2", "session": "B",
                            "protocol": "chat"})
    alvo = server._journal_path()
    with open(alvo, "ab") as f:  # queda no meio da gravação do evento T3
        f.write(b'{"ev":"start","id":"T3","ts":999')
    resumo.update(journal_existe=alvo.is_file(), tamanho=alvo.stat().st_size)
elif modo == "reiniciar":
    orfaos = server._journal_check_boot()
    resumo["orfaos"] = [ev.get("id") for ev in orfaos]
    resumo["journal_old"] = (estado / "turns_journal.jsonl.old").is_file()
    sess = server._load_sessions()
    resumo["antes"] = sorted(sess)
    server.state["pool"] = None
    server.state["evidencias"] = {}
    server._expire_stale_conv(sess, "A")
    server._expire_stale_conv(sess, "B")
    resumo["depois"] = sorted(sess)
    n = server._media_map_load()
    mapa = server.state.get("media_map") or {}
    resumo["media_count"] = n
    resumo["mime"] = next((i.get("mime") for i in mapa.values()), None)
    alvo = server._media_cache_path(server._media_sha(URL))
    resumo["cache_ok"] = alvo.is_file() and alvo.read_bytes() == BYTES_FIXTURE
    resumo["pendentes"] = len(server.state.get("pending_invokes") or {})
elif modo == "reiniciar_truncado":
    orfaos = server._journal_check_boot()
    resumo["orfaos"] = [ev.get("id") for ev in orfaos]
    resumo["pendentes"] = len(server.state.get("pending_invokes") or {})

print("RESULTADO " + json.dumps(resumo, ensure_ascii=False))
'''


def _env_isolado(tmp_path: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("MUSE_")}
    env["MUSE_STATE_DIR"] = str(tmp_path / "estado")
    env["MUSE_MEDIA_CACHE_DIR"] = str(tmp_path / "cache")
    env["MUSE_RESPONSES_DB"] = str(tmp_path / "estado" / "responses.db")
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _rodar_driver(modo: str, env: dict) -> dict:
    proc = subprocess.run(
        [sys.executable, "-B", "-c", DRIVER, modo],
        cwd=ROOT, env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=180)
    detalhe = (proc.stdout[-1500:] + "\n---stderr---\n" + proc.stderr[-1500:])
    assert proc.returncode == 0, f"driver {modo} rc={proc.returncode}\n{detalhe}"
    linhas = [l for l in proc.stdout.splitlines() if l.startswith("RESULTADO ")]
    assert linhas, f"driver {modo} sem resultado:\n{detalhe}"
    return json.loads(linhas[-1][len("RESULTADO "):])


def test_reinicio_limpo_persiste_sessao_midia_bytes_e_marcador(tmp_path):
    env = _env_isolado(tmp_path)
    estado = tmp_path / "estado"

    r1 = _rodar_driver("configurar", env)
    assert r1["sessoes"] == ["A", "B"]
    assert r1["journal_existe"] is True
    assert (estado / "sessions.json").is_file()
    assert (estado / "media_map.json").is_file()
    assert (estado / "turns_journal.jsonl").is_file()

    # Reinício REAL: segundo processo sobre o mesmo diretório de estado.
    r2 = _rodar_driver("reiniciar", env)
    assert r2["orfaos"] == ["T1"], "órfão do turno interrompido deve ser identificado"
    assert r2["journal_old"] is True, "journal deve ser rotacionado no boot"
    assert r2["antes"] == ["A", "B"], "ambas as sessões persistem legitimamente"
    assert r2["depois"] == ["A"], "sessão ociosa > TTL expira sem apagar a vizinha"
    assert r2["media_count"] == 1, "mapa de mídia deve recarregar o registro válido"
    assert r2["mime"] == "video/mp4", "MIME persistido deve sobreviver ao boot"
    assert r2["cache_ok"] is True, "bytes de cache devem ser recuperáveis após reinício"
    assert r2["pendentes"] == 0, "reinício nunca executa ferramenta nem mantém pendência"


def test_reinicio_com_journal_truncado_isola_linha_parcial(tmp_path):
    env = _env_isolado(tmp_path)
    _rodar_driver("configurar_truncado", env)
    r2 = _rodar_driver("reiniciar_truncado", env)
    assert r2["orfaos"] == ["T2"], "linha truncada é ignorada; turno legítimo é órfão"
    assert r2["pendentes"] == 0, "boot não reexecuta ferramenta de turno morto"
