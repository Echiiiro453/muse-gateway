"""Parse puro de recibos de execucao de testes.

Sem I/O: apenas interpreta o texto recebido.

``parse_receipt(text)`` devolve ``(executou, falhou, aprovados)`` e
``parse_details(text)`` devolve a tupla estendida
``(executou, falhou, aprovados, falhas, ignorados)``. Nestas tuplas:

- ``executou``: ha resumo de testes (pytest, portugues ou JSON);
- ``falhou``: houve falha/erro, exit code nao-zero, permissao negada
  ou timeout;
- ``aprovados``: total aprovado do resumo, ou ``None`` quando nao ha
  resumo confiavel;
- ``falhas``/``ignorados``: contagens do resumo (``0`` quando ausentes
  em resumo conhecido), ou ``None`` quando indeterminadas. Em
  particular, ``falhas`` e ``None`` em falha de infraestrutura ou exit
  nao-zero sem falhas de testes, e em qualquer conflito de totais.

Totais conflitantes nunca sao somados: quantidades distintas no mesmo
recibo resultam em ``(True, True, None)`` / ``(True, True, None, None,
None)``. Entrada desconhecida ou hostil (gigante, JSON muito profundo,
contagens absurdas) resulta em desconhecido, sem excecoes.

JSON so e aceito como primeiro objeto completo do texto (via
``JSONDecoder.raw_decode``), opcionalmente seguido de nova linha e
resumo em texto; JSON embutido arbitrariamente em logs nao e recibo.
"""
from __future__ import annotations

import json
import re
import unicodedata

__all__ = ["parse_receipt", "parse_details"]

_MAX_TEXT = 65536
_MAX_COUNT = 1_000_000
_COUNT = r"(?<![\d.-])(\d+)\s+"
_PASSED_PATTERNS = (
    _COUNT + r"(?:testes?\s+)?(?:passed|passaram|passou|aprovados?|aprovadas?)\b",
    r"\b(?:passed|aprovados?)\s*[:=]\s*(\d+)\b",
)
_FAILED_PATTERNS = (
    _COUNT + r"(?:testes?\s+)?(?:failed|falharam|falhou|reprovados?|reprovadas?)\b",
    r"\b(?:failed|reprovados?)\s*[:=]\s*(\d+)\b",
)
_SKIPPED_PATTERNS = (
    _COUNT + r"(?:testes?\s+)?(?:skipped|ignorados?|pulados?)\b",
    r"\b(?:skipped|ignorados?)\s*[:=]\s*(\d+)\b",
)
_ERROR_PATTERNS = (
    _COUNT + r"(?:errors?|erros?)\b",
    r"\b(?:errors?|erros?)\s*[:=]\s*(\d+)\b",
)
_EXIT_PATTERNS = (
    r"\bexit[_ ]?code\s*[:=]?\s*(-?\d+)\b",
    r"\bcodigo de saida\s*[:=]?\s*(-?\d+)\b",
    r"\breturn[_ ]?code\s*[:=]?\s*(-?\d+)\b",
)
# Marcadores de falha com fronteiras: nome de arquivo/teste como
# test_timeout.py ou test_permission_denied.py nao e falha real, pois o
# marcador ali esta colado a _ ou a .py. Pontuacao de frase continua ok.
_FAILURE_PATTERNS = tuple(
    re.compile(r"(?<![\w.-])" + re.escape(marker) + r"(?![\w-]|\.\w)")
    for marker in (
        # Permissao negada (EN/PT e nomes de excecao/errno).
        "permission denied",
        "permissionerror",
        "permissao negada",
        "access denied",
        "acesso negado",
        "operation not permitted",
        "not permitted",
        "eacces",
        # Timeout (EN/PT e nome de excecao).
        "timeout",
        "timed out",
        "time out",
        "timeouterror",
        "timeoutexpired",
        "tempo limite excedido",
        "tempo esgotado",
        "deadline exceeded",
    )
)
_JSON_KEYS = ("passed", "failed", "skipped", "exit_code")
_UNKNOWN = (False, False, None, None, None)


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _counts(patterns, text: str) -> set[int]:
    found: set[int] = set()
    for pattern in patterns:
        for value in re.findall(pattern, text):
            # Nunca converter sequencia longa: vira contagem gigante e o
            # chamador classifica a entrada como desconhecida.
            found.add(int(value) if len(value) <= 9 else _MAX_COUNT + 1)
    return found


def _object_no_duplicates(pairs):
    """object_pairs_hook: chave repetida invalida, nao escolhe a ultima."""
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate key: %r" % (key,))
        obj[key] = value
    return obj


def _valid_json_receipt(obj) -> dict | None:
    """Devolve os campos validos, ou None se nao for recibo JSON valido."""
    if not isinstance(obj, dict):
        return None
    present = {key: obj[key] for key in _JSON_KEYS if key in obj}
    if not present:
        return None
    for key, value in present.items():
        # bool e subclasse de int: rejeitar explicitamente. Contagens
        # gigantes tambem nao sao recibo confiavel.
        if (isinstance(value, bool) or not isinstance(value, int)
                or (value < 0 and key != "exit_code") or abs(value) > _MAX_COUNT):
            return None
    return present


def parse_details(text: str) -> tuple[bool, bool, int | None,
                                       int | None, int | None]:
    """(executou, falhou, aprovados, falhas, ignorados); ver modulo."""
    if not isinstance(text, str) or not text.strip():
        return _UNKNOWN
    # Limitar o trabalho sobre saida nao confiavel e recusar contagens
    # com digitos demais antes de qualquer conversao.
    if len(text) > _MAX_TEXT or re.search(r"\d{10}", text):
        return _UNKNOWN

    passed_counts: set[int] = set()
    failed_counts: set[int] = set()
    skipped_counts: set[int] = set()
    error_counts: set[int] = set()
    exit_codes: set[int] = set()
    summary = False
    remainder = text
    json_remainder = False

    stripped = text.strip()
    if stripped.startswith("{"):
        # Apenas o primeiro objeto completo e um recibo JSON. Depois dele
        # so se aceita fim do texto ou nova linha + resumo em texto;
        # JSON citado/embutido em logs pode ser uma entrada de teste.
        try:
            decoder = json.JSONDecoder(
                object_pairs_hook=_object_no_duplicates)
            obj, end = decoder.raw_decode(stripped)
        except (ValueError, RecursionError):
            return _UNKNOWN
        fields = _valid_json_receipt(obj)
        if fields is None:
            return _UNKNOWN
        rest = stripped[end:]
        if rest.strip():
            if rest[0] not in "\r\n" or rest.lstrip().startswith("{"):
                return _UNKNOWN
            remainder = rest
            json_remainder = True
        else:
            remainder = ""
        if "passed" in fields:
            passed_counts.add(fields["passed"])
            summary = True
        if "failed" in fields:
            failed_counts.add(fields["failed"])
            summary = True
        if "skipped" in fields:
            skipped_counts.add(fields["skipped"])
            summary = True
        if "exit_code" in fields:
            exit_codes.add(fields["exit_code"])

    normalized = _normalize(remainder)
    # Grouping is locale-specific. Only normalize a whole grouped count
    # immediately followed by an unambiguous result label.
    normalized = re.sub(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?=\s+(?:passed|failed|skipped|errors?)\b)",
                        lambda m: m[0].replace(",", ""), normalized)
    normalized = re.sub(r"(?<![\d.,])\d{1,3}(?:\.\d{3})+(?=\s+(?:testes?\s+)?(?:passaram|aprovados|falharam|ignorados)\b)",
                        lambda m: m[0].replace(".", ""), normalized)
    # NFKD pode criar digitos que a guarda do texto original nao viu
    # (ex.: sobrescrito repetido vira sequencia longa de digitos).
    if len(normalized) > _MAX_TEXT or re.search(r"\d{10}", normalized):
        return _UNKNOWN
    text_passed = _counts(_PASSED_PATTERNS, normalized)
    text_failed = _counts(_FAILED_PATTERNS, normalized)
    text_skipped = _counts(_SKIPPED_PATTERNS, normalized)
    text_errors = _counts(_ERROR_PATTERNS, normalized)
    text_exit: set[int] = set()
    for pattern in _EXIT_PATTERNS:
        text_exit.update(int(v) for v in re.findall(pattern, normalized))
    marker_failure = any(p.search(normalized) for p in _FAILURE_PATTERNS)
    if json_remainder and not (text_passed or text_failed or text_skipped
                                or text_errors or text_exit
                                or marker_failure):
        # JSON completo seguido de lixo que nao e resumo, codigo de
        # saida nem falha reconhecida nao valida sucesso.
        return _UNKNOWN
    passed_counts |= text_passed
    failed_counts |= text_failed
    skipped_counts |= text_skipped
    error_counts |= text_errors
    exit_codes |= text_exit
    if passed_counts or failed_counts or skipped_counts or error_counts:
        summary = True

    all_counts = (passed_counts | failed_counts | skipped_counts
                  | error_counts)
    if any(count > _MAX_COUNT for count in all_counts):
        return _UNKNOWN
    exit_failure = any(code != 0 for code in exit_codes)

    if not summary:
        if marker_failure or exit_failure:
            return (False, True, None, None, None)
        return _UNKNOWN

    # Nao somar (nem escolher entre) totais conflitantes.
    if (len(passed_counts) > 1 or len(failed_counts) > 1
            # A JSON test result and its wrapper process can legitimately
            # have different exit codes. Either failure still takes priority.
            or len(skipped_counts) > 1 or len(error_counts) > 1 or len(text_exit) > 1):
        return (True, True, None, None, None)

    approved = next(iter(passed_counts)) if passed_counts else 0
    skipped = next(iter(skipped_counts)) if skipped_counts else 0
    test_failures = next(iter(failed_counts)) if failed_counts else 0
    infra_failure = (
        any(count > 0 for count in error_counts)
        or exit_failure
        or marker_failure
    )
    failed = test_failures > 0 or infra_failure
    # Falha de infraestrutura/exit sem falhas de testes: a quantidade de
    # testes falhos e indeterminada, nao zero.
    failed_count = None if infra_failure and test_failures == 0 else test_failures
    return (True, failed, approved, failed_count, skipped)


def parse_receipt(text: str) -> tuple[bool, bool, int | None]:
    """(executou, falhou, aprovados): projecao de parse_details."""
    ran, failed, approved, _failed_count, _skipped = parse_details(text)
    return (ran, failed, approved)
