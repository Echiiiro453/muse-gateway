"""Validação local em duas fases, sem chamadas à Muse real."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
MINIMOS = {
    "test_skill_midia": 12, "test_expiracao_journal_regressao": 3,
    "test_seis_asgi": 1, "test_sonda_300_local": 1,
    "test_goal_review_numbers": 2, "test_goal_review_sonda": 1,
    "test_goal_review_f1_f4": 1, "test_goal_review_package": 3,
    "test_sessao_longa_ensaio": 1,
}

def exigir(ok, msg):
    if not ok:
        raise RuntimeError(msg)

def fontes():
    dados = {}
    for pasta in ["muse", "scripts", "tests"]:
        for p in (ROOT / pasta).rglob("*"):
            if p.is_file() and p.suffix in {".py", ".mts", ".ts", ".txt"}:
                dados[p.relative_to(ROOT).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    for nome in ("server.py", "requirements.txt", "requirements-dev.txt",
                 "pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini"):
        p = ROOT / nome
        if p.is_file():
            dados[nome] = hashlib.sha256(p.read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps(dados, sort_keys=True).encode()).hexdigest()

def selecionar_node(env):
    raiz = ROOT / ".venv" / "node24" / "node_modules" / "node" / "bin"
    nome = "node.exe" if os.name == "nt" else "node"
    for p in (raiz / nome, shutil.which("node")):
        if not p or not Path(p).is_file():
            continue
        try:
            versao = subprocess.check_output([str(p), "--version"], env=env,
                text=True, timeout=15).strip()
        except (OSError, subprocess.SubprocessError):
            continue
        if versao.startswith("v24."):
            env["PATH"] = str(Path(p).resolve().parent) + os.pathsep + env.get("PATH", "")
            return versao
    raise RuntimeError("Node 24 ausente no ambiente do painel ou no .venv")

def executar(args, env, limite, log=None):
    ret = subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env,
                         stdout=log, stderr=subprocess.STDOUT, timeout=limite)
    exigir(ret.returncode == 0, f"{args[0]} terminou com código {ret.returncode}")

def conferir_xml(path):
    casos = list(ET.parse(path).iter("testcase"))
    exigir(casos, "Nenhum caso JUnit")
    contagem = dict.fromkeys(MINIMOS, 0)
    pulados = 0
    for c in casos:
        origem = c.get("classname", "").split(".")
        exigir(c.find("error") is None and c.find("failure") is None, "JUnit com erro")
        skip = c.find("skipped") is not None
        pulados += int(skip)
        for nome in contagem:
            if nome in origem:
                exigir(not skip, "Omissão obrigatória em " + nome)
                contagem[nome] += 1
    for nome, minimo in MINIMOS.items():
        exigir(contagem[nome] >= minimo, f"{nome}: cobertura ausente ou parcial")
    print("JUNIT", len(casos) - pulados, "APROVADOS", pulados, "PULADOS", flush=True)

def conferir_carga(d):
    m, a, r = d["meta"], d["aggregate"], d["runtime"]
    exigir(m["mode"] == "offline_gateway" and m["status"] == "completed", "Modo incorreto")
    exigir(m["traffic"] is False and m["simulated_client"] is True
           and m["gateway_exercised"] is True, "Modo de tráfego incorreto")
    exigir(m["network_blocked_attempts"] == 0 and m["pool_max_conns"] == 6,
           "Rede ou tamanho do pool incorreto")
    exigir(a["requests_done"] == a["requests_planned"] == a["ok"] == 1000
           and a["errors"] == 0 and a["gate"]["passed"] is True, "Carga incompleta")
    exigir(len(a["summary_by_type"]) >= 16 and a["conversations"]["cross_marker_violations"] == 0,
           "Modalidades ausentes ou conversas misturadas")
    exigir(a["simulated_client"]["session_slot_violations"] == 0, "Sessão trocada")
    t = a["tokens"]
    exigir(t["estimated"] is True and t["total_tokens"] > 0 and
           t["total_tokens"] == t["input_tokens"] + t["output_tokens"], "Uso inconsistente")
    exigir(all(r[k] == 0 for k in ("pending_invokes", "pool_entries", "conv_locks",
                                    "init_locks", "bg_tasks")), "Recursos pendentes")
    print("CARGA", a["ok"], "ERROS", a["errors"], "TOKENS_EST", t["total_tokens"], flush=True)

def main():
    exigir(sys.version_info >= (3, 11) and __debug__, "Use Python 3.11+ sem -O")
    exigir((ROOT / "server.py").is_file(), "Raiz incorreta")
    exigir(not sys.argv[1:], "O validador não aceita filtros")
    antes = fontes()
    with tempfile.TemporaryDirectory(prefix="muse-noite-") as tmp:
        base = Path(tmp)
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith("MUSE_")}
        for k in ["PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONOPTIMIZE", "PYTHONPATH"]:
            env.pop(k, None)
        env.update(MUSE_STATE_DIR=tmp, MUSE_MEDIA_CACHE_DIR=str(base / "cache"),
                   MUSE_TURNS_JOURNAL="off", MUSE_RESPONSES_DB=str(base / "test.db"),
                   PYTHONIOENCODING="utf-8", ALLOW_GOAL_BATTERY_SKIP="0")
        print("Python", sys.version.split()[0], "Node", selecionar_node(env),
              "FONTES", antes, flush=True)
        xml = base / "suite.xml"
        executar(["-m", "pytest", "-q", "-ra", "--tb=short", "-p", "no:cacheprovider",
                  "--junitxml", str(xml), "tests"], env, 2400)
        conferir_xml(xml)
        rel = base / "carga.json"
        with (base / "carga.log").open("wb") as log:
            executar(["scripts/soak_stability.py", "--offline-gateway", "--requests", "1000",
                      "--seed", "1234", "--pace", "virtual", "--duration-minutes", "30",
                      "--checkpoint-every", "50", "--report", str(rel)], env, 1200, log)
        conferir_carga(json.loads(rel.read_text(encoding="utf-8")))
    exigir(antes == fontes(), "Fontes alteradas durante a validação. Repetir na árvore estável.")
    print("NOITE_GATEWAY_OK", antes)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("NOITE_GATEWAY_FALHOU", type(exc).__name__, str(exc)[:400], file=sys.stderr)
        raise SystemExit(1)
