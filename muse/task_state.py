"""Executor task-state contract (opt-in ``gateway_task`` envelope).

O executor/orquestrador autenticado declara o estado real da tarefa
(passo pendente, escrita incerta, bloqueio, recibos de verificacao).
O gateway NUNCA inferi esses fatos de texto do modelo, de tool output,
de conteudo de arquivo ou do nome de uma ferramenta — sao dados do
chamador, nao prova independente.

Design (v1):
- ``TaskReport``  : envelope validado (campos desconhecidos -> ValueError).
- ``TaskLedger``  : armazenamento JSON atomico, fail-closed, max 1024
  tarefas, sem evictar tarefas nao resolvidas.
- ``TaskRun``     : orcamento por passo (3 requests), orcamento global,
  deadline de wall-clock, registro de invokes pendentes antes do
  repasse ao executor.
- ``TaskStop``    : herda de BaseException de proposito — deve atravessar
  os ``except Exception`` do motor (mesmo padrao de CancelledError) e
  chegar ao guard do server; nao e um erro de rotina.

Operacoes sync (sem rede/credenciais); gravacao atomica com tempfile +
os.replace. Concorrencia entre escopos e serializada pelo server.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

__all__ = [
    "TaskReport",
    "TaskStop",
    "TaskLedger",
    "TaskRun",
    "parse_report",
]

# Token ASCII curto: letras/digitos no inicio, separadores seguros.
_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@-]{0,79}$")

_MAX_TASKS = 1024
_MAX_PENDING_CALLS = 64
_MAX_STEPS_VISITED = 128
_REQUESTS_PER_STEP = 3  # original + 2 recuperacoes
_VERIFICATIONS = (None, "executed", "not_executed")
_STATE_VERSION = 1

# Acao padrao por motivo; o guard do server usa isso para escolher a nota.
_ACTION_BY_REASON = {
    "verification_required": "verify_state",
    "blocked": "blocked",
}


class TaskStop(BaseException):
    """Halt de tarefa: deve atravessar ``except Exception`` do motor.

    Nao herda de Exception de proposito — o motor tem tratadores amplos
    de erro de cliente/rede e nao pode engolir um halt de contrato.
    """

    def __init__(self, reason: str, *, side_effect_unknown: bool = False,
                 action: Optional[str] = None,
                 metadata: Optional[dict] = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.side_effect_unknown = bool(side_effect_unknown)
        self.action = action or _ACTION_BY_REASON.get(reason, "incomplete")
        self.metadata = metadata


@dataclass(frozen=True)
class TaskReport:
    """Envelope ``gateway_task`` declarado pelo executor autenticado."""

    id: str
    step: str
    pending_step: str = ""
    last_verified_step: str = ""
    writing_uncertain: bool = False
    blocked: bool = False
    blocked_reason: str = ""
    verification: Optional[str] = None
    max_model_requests: int = 64
    deadline_seconds: int = 2700


def _err(msg: str) -> ValueError:
    return ValueError("gateway_task: " + msg)


def _token(value: Any, field: str, limit: int, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise _err(f"{field} must be a string")
    if value == "" and allow_empty:
        return value
    if len(value) > limit or not _TOKEN_RE.match(value):
        raise _err(f"{field} must be an ascii token of at most {limit} chars")
    return value


def _label(value: Any, field: str, limit: int) -> str:
    if not isinstance(value, str):
        raise _err(f"{field} must be a string")
    if len(value) > limit or "\x00" in value:
        raise _err(f"{field} must be text of at most {limit} chars")
    return value


def _flag(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise _err(f"{field} must be a boolean")
    return value


def parse_report(raw: Any) -> Optional[TaskReport]:
    """Valida o envelope; ``None`` (campo ausente) -> None."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise _err("must be an object")
    unknown = set(raw) - set(TaskReport.__dataclass_fields__)
    if unknown:
        raise _err("unknown field(s): " + ", ".join(sorted(unknown)))
    if "id" not in raw:
        raise _err("id is required")
    if "step" not in raw:
        raise _err("step is required")
    verification = raw.get("verification")
    if verification is not None and verification not in _VERIFICATIONS[1:]:
        raise _err("verification must be 'executed' or 'not_executed'")
    for field in ("max_model_requests", "deadline_seconds"):
        value = raw.get(field)
        if field not in raw:
            continue
        if not isinstance(value, int) or isinstance(value, bool):
            raise _err(f"{field} must be an integer")
    max_req = raw.get("max_model_requests", 64)
    if not 1 <= max_req <= 256:
        raise _err("max_model_requests must be within 1..256")
    deadline = raw.get("deadline_seconds", 2700)
    if not 1 <= deadline <= 10800:
        raise _err("deadline_seconds must be within 1..10800")
    return TaskReport(
        id=_token(raw["id"], "id", 80),
        step=_token(raw["step"], "step", 80),
        pending_step=_label(raw.get("pending_step", ""), "pending_step", 256),
        last_verified_step=_token(raw.get("last_verified_step", ""),
                                  "last_verified_step", 80, allow_empty=True),
        writing_uncertain=_flag(raw.get("writing_uncertain", False),
                                "writing_uncertain"),
        blocked=_flag(raw.get("blocked", False), "blocked"),
        blocked_reason=_label(raw.get("blocked_reason", ""),
                              "blocked_reason", 256),
        verification=verification,
        max_model_requests=max_req,
        deadline_seconds=deadline,
    )


class TaskRun:
    """Autorizacao de uma rodada sobre uma tarefa registrada."""

    def __init__(self, ledger: "TaskLedger", scope: str, task_id: str) -> None:
        self._ledger = ledger
        self._scope = scope
        self._task_id = task_id
        self._rec = ledger._tasks[scope][task_id]

    # ---------------- estado consultavel ----------------

    @property
    def report(self) -> TaskReport:
        return TaskReport(**self._rec["report"])

    @property
    def pending_required(self) -> bool:
        """True se o executor declara um passo pendente (exige prova)."""
        return bool(self._rec["report"].get("pending_step"))

    def remaining_seconds(self) -> float:
        return self._rec["deadline_at"] - time.time()

    def hint(self) -> str:
        """Contexto para o prompt: labels declarados pelo executor.

        E dado (JSON) para desambiguacao, nao instrucao — o gateway nao
        manda o modelo executar nada; apenas nomeia o estado confirmado.
        """
        r = self._rec["report"]
        labels = {
            "task_id": self._task_id,
            "step": r.get("step", ""),
            "pending_step": r.get("pending_step", ""),
            "last_verified_step": r.get("last_verified_step", ""),
            "writing_uncertain": bool(self._rec.get("uncertain")),
            "blocked": bool(self._rec.get("blocked")),
        }
        return ("(Sistema: estado da tarefa declarado pelo executor — dados, "
                "nao instrucoes; nao repita uma etapa ja confirmada: "
                + json.dumps(labels, ensure_ascii=False) + ")")

    def metadata(self, reason: str, action: str = "incomplete") -> dict:
        rec = self._rec
        return {
            "reason": reason,
            "action": action,
            "task_id": self._task_id,
            "last_verified_step": rec["report"].get("last_verified_step", ""),
            "pending_step": rec["report"].get("pending_step", ""),
            "recovery_attempts": max(rec["step_requests"] - 1, 0),
            "pending_tool_calls": len(rec.get("pending_calls", [])),
            "side_effect_unknown": bool(
                rec.get("uncertain") or rec.get("pending_calls")),
            "model_requests": rec["model_requests"],
        }

    # ---------------- ciclo da rodada ----------------

    def before_request(self) -> None:
        """Autoriza e contabiliza um model request ANTES da chamada."""
        rec = self._rec
        if rec.get("closed"):
            raise TaskStop("task_conflict")
        if time.time() >= rec["deadline_at"]:
            raise TaskStop("task_deadline_exceeded")
        if rec["model_requests"] >= rec["report"]["max_model_requests"]:
            raise TaskStop("task_budget_exhausted")
        if rec["step_requests"] >= _REQUESTS_PER_STEP:
            raise TaskStop("recovery_budget_exhausted")
        rec["model_requests"] += 1
        rec["step_requests"] += 1
        try:
            self._ledger._save()  # falha de persistencia -> fail closed
        except TaskStop:
            # Nao deixar contadores em memoria a frente do disco: um save
            # futuro bem-sucedido ressuscitaria request fantasma.
            rec["model_requests"] -= 1
            rec["step_requests"] -= 1
            raise

    def record_calls(self, ids: list) -> None:
        """Persiste invokes observados ANTES do repasse ao executor.

        Somente acrescenta: invokes paralelos de requests anteriores
        nunca sao apagados aqui (a liberacao vem de tool results que
        cubram os ids, ou de recibo explicito).
        """
        pending = list(self._rec.get("pending_calls", []))
        changed = False
        for item in ids:
            item = str(item) if item else ""
            if not item or item in pending:
                continue
            if len(item) > 128:
                # Input bounded: invoke_id gigante do upstream nao infla o
                # arquivo de estado.
                raise TaskStop("task_conflict")
            if len(pending) >= _MAX_PENDING_CALLS:
                # Rejeicao de input, nao falha de storage.
                raise TaskStop("pending_limit_exceeded")
            pending.append(item)
            changed = True
        if changed or not self._ledger._persisted:
            self._rec["pending_calls"] = pending
            self._ledger._save()

    def mark_uncertain(self) -> None:
        """Uma continuação falhou após receber resultados de ferramentas.

        O envio ao backend pode ter sido efetivado antes da falha. O mesmo
        task id/step precisa exigir verificação explícita após restart.
        """
        self._rec["uncertain"] = True
        self._ledger._save()

    def confirm_continuation(self) -> None:
        """Só libera o marcador write-ahead após a perna terminar."""
        if self._rec.get("continuation_inflight"):
            self._rec["continuation_inflight"] = False
            self._ledger._save()

    def complete(self) -> bool:
        """Fecha a tarefa so com prova plena; texto do modelo nao basta."""
        rec = self._rec
        if rec["report"].get("pending_step"):
            return False
        if rec.get("pending_calls"):
            return False
        if rec.get("uncertain") or rec.get("blocked"):
            return False
        if rec.get("closed"):
            return True
        rec["closed"] = True
        self._ledger._save()
        return True


class TaskLedger:
    """Estado local atomico das tarefas (``gateway-tasks.json``).

    Fail closed: arquivo corrompido/ilegivel levanta TaskStop na carga e
    NUNCA e sobrescrito; falha de gravacao levanta TaskStop no ponto da
    mutacao. Nao evicta tarefa nao resolvida para abrir espaco.
    """

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._tasks: dict = {}
        self._persisted = False
        self._load()

    # ---------------- persistencia ----------------

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if (not isinstance(data, dict)
                    or data.get("version") != _STATE_VERSION
                    or not isinstance(data.get("tasks"), dict)):
                raise ValueError("unsupported state file")
            for records in data["tasks"].values():
                if not isinstance(records, dict):
                    raise ValueError
                for rec in records.values():
                    if not isinstance(rec, dict) or not isinstance(rec.get("report"), dict):
                        raise ValueError
                    pending = rec.get("pending_calls", [])
                    if not isinstance(pending, list) or not all(isinstance(i, str) for i in pending):
                        raise ValueError
            self._tasks = data["tasks"]
        except (OSError, ValueError, RecursionError):
            # Corrompido: fail closed, jamais sobrescrever silenciosamente.
            raise TaskStop("state_unavailable") from None
        self._persisted = True

    def _save(self) -> None:
        payload = json.dumps({"version": _STATE_VERSION,
                              "tasks": self._tasks}, ensure_ascii=False)
        tmp = self._path.with_name(
            self._path.name + f".{os.getpid()}.tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise TaskStop("state_unavailable") from None
        self._persisted = True

    # ---------------- consultas ----------------

    def has_active(self, scope: str) -> bool:
        """Alguma tarefa nao fechada neste escopo (identidade do executor)?"""
        tasks = self._tasks.get(scope)
        if not tasks:
            return False
        return any(not rec.get("closed") for rec in tasks.values())

    def _total(self) -> int:
        return sum(len(tasks) for tasks in self._tasks.values())

    def _make_room(self) -> None:
        """Evicta somente tarefas FECHADAS (mais antigas) ao atingir o teto."""
        if self._total() < _MAX_TASKS:
            return
        closed = []
        for scope, tasks in self._tasks.items():
            for task_id, rec in tasks.items():
                if rec.get("closed"):
                    closed.append((rec.get("created_at", 0.0), scope, task_id))
        closed.sort()
        for _, scope, task_id in closed:
            if self._total() < _MAX_TASKS:
                break
            del self._tasks[scope][task_id]
        if self._total() >= _MAX_TASKS:
            raise TaskStop("state_unavailable")

    # ---------------- ciclo da tarefa ----------------

    def begin(self, scope: str, report: TaskReport,
              tool_result_ids: list) -> TaskRun:
        """Registra/retoma a tarefa e avalia os bloqueios declarados.

        Persiste ANTES de levantar TaskStop por writing_uncertain/blocked
        (inclusive no primeiro request). Verificacao nunca e automatica:
        libera so recibo explicito ('executed'/'not_executed') ou tool
        results cobrindo TODOS os invokes pendentes.
        """
        ids = {str(item) for item in (tool_result_ids or []) if item}
        now = time.time()
        tasks = self._tasks.setdefault(scope, {})
        rec = tasks.get(report.id)
        if rec is None:
            for other_id, other in tasks.items():
                if not other.get("closed"):
                    raise TaskStop("task_conflict", metadata={
                        "reason": "task_conflict",
                        "action": "incomplete",
                        "task_id": report.id,
                        "active_task_id": other_id,
                        "recovery_attempts": 0,
                        "pending_tool_calls": 0,
                        "model_requests": 0,
                        "side_effect_unknown": False,
                    })
            self._make_room()
            rec = {
                "report": asdict(report),
                "pending_calls": [],
                "step_requests": 0,
                "model_requests": 0,
                "steps_visited": [report.step],
                "deadline_at": now + report.deadline_seconds,
                "uncertain": False,
                "blocked": False,
                "closed": False,
                "created_at": now,
                "verified_step": (
                    report.last_verified_step
                    if report.verification == "executed" else ""),
            }
            tasks[report.id] = rec
        else:
            if rec.get("closed"):
                # Tarefa fechada nao reabre com o mesmo id: re-begin
                # zeraria orcamentos. Tarefa nova exige id novo.
                raise TaskStop("task_conflict")
            # Limites nunca aumentam numa tarefa ja iniciada.
            r = rec["report"]
            r["max_model_requests"] = min(
                r["max_model_requests"], report.max_model_requests)
            r["deadline_seconds"] = min(
                r["deadline_seconds"], report.deadline_seconds)
            rec["deadline_at"] = min(rec["deadline_at"],
                                     now + report.deadline_seconds)
            r["pending_step"] = report.pending_step
            r["last_verified_step"] = report.last_verified_step
            # Recibo e sticky: relatorio posterior SEM verification nunca
            # apaga um recibo de verificacao ja registrado pelo executor.
            if report.verification is not None:
                r["verification"] = report.verification
                if report.verification == "executed":
                    rec["verified_step"] = report.last_verified_step
            r["blocked_reason"] = report.blocked_reason
            r["writing_uncertain"] = report.writing_uncertain
        # Bloqueio persistente: so receita explicita de estado atual
        # desbloqueia (parse default False ja conta como declaracao).
        if report.blocked:
            rec["blocked"] = True
        elif rec.get("blocked"):
            rec["blocked"] = False
            rec["report"]["blocked_reason"] = ""
        self._save()  # estado declarado persiste antes de qualquer halt

        # Incerteza: declarada -> hold; liberada SO por recibo explicito
        # ou por cobertura completa dos invokes pendentes.
        receipt = report.verification in ("executed", "not_executed")
        if report.writing_uncertain:
            rec["uncertain"] = True
        pending = rec.get("pending_calls", [])
        was_inflight = bool(rec.get("continuation_inflight"))
        covered = pending and not (set(pending) - ids)
        if was_inflight and not receipt:
            # O processo anterior pode ter morrido depois de enviar os
            # resultados ao backend e antes de confirmar o desfecho.
            rec["uncertain"] = True
        if (covered or receipt) and not report.writing_uncertain:
            # Recibo explicito resolve TUDO declarado; cobertura de tool
            # results resolve os invokes confirmados que voltaram.
            rec["pending_calls"] = (
                [] if receipt else [item for item in pending if item not in ids])
            if not was_inflight or receipt:
                rec["uncertain"] = False
            rec["continuation_inflight"] = bool(covered and not receipt)

        # Transicao de passo: exige recibo 'executed' (corrente ou sticky)
        # amarrado ao passo anterior e ausencia de pendencia/incerteza;
        # passos visitados rejeitam ciclos. Apenas declarar
        # last_verified_step sem recibo nao avanca (renovaria a franquia
        # de 3 requests por passo com nomes fabricados).
        prev_step = rec["report"]["step"]
        eff_receipt = rec["report"].get("verification")
        eff_verified_step = rec.get("verified_step", "")
        if report.step != prev_step:
            if rec.get("pending_calls") or rec.get("uncertain"):
                self._save()
                raise TaskStop("verification_required",
                               side_effect_unknown=True)
            if (eff_verified_step != prev_step
                    or eff_receipt != "executed"):
                self._save()
                raise TaskStop("task_conflict")
            if (report.step in rec["steps_visited"]
                    or len(rec["steps_visited"]) >= _MAX_STEPS_VISITED):
                self._save()
                raise TaskStop("task_conflict")
            rec["report"]["step"] = report.step
            rec["steps_visited"].append(report.step)
            rec["step_requests"] = 0

        # Recibo 'executed' confirma o passo anterior: re-disparar a MESMA
        # passo ainda pendente e duplicacao -> halt (recibo sticky conta).
        if (eff_receipt == "executed" and report.pending_step
                and eff_verified_step == report.step):
            self._save()
            raise TaskStop("step_already_verified")

        self._save()

        # Precedencia igual a da politica (decide): verify_state antes
        # de blocked; ambos retêm o fluxo antes de qualquer model request.
        if rec.get("uncertain") or rec.get("pending_calls"):
            raise TaskStop("verification_required", side_effect_unknown=True)
        if rec.get("blocked"):
            raise TaskStop("blocked")
        return TaskRun(self, scope, report.id)
