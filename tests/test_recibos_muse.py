"""Recibos de testes: muse.test_receipt.parse_receipt (offline, puro)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muse.test_receipt import parse_details, parse_receipt  # noqa: E402


@pytest.mark.parametrize("text,expected", [
    # Resumos validos (pytest e variantes).
    ("11 passed, 1 failed", (True, True, 11)),
    ("1 failed, 11 passed", (True, True, 11)),
    ("12 passed in 1.02s", (True, False, 12)),
    ("1 failed", (True, True, 0)),
    ("12 passed, 2 warnings", (True, False, 12)),
    ("11 passed, 1 error", (True, True, 11)),
    # Controle: subtests nao somam nem conflitam com o total.
    ("12 passed, 27 subtests passed in 1.02s", (True, False, 12)),
    # Zero aprovados / skipped.
    ("0 passed, 12 skipped", (True, False, 0)),
    ("12 skipped", (True, False, 0)),
    ("0 passed, 1 failed", (True, True, 0)),
    # Portugues.
    ("12 testes passaram", (True, False, 12)),
    ("11 passaram, 1 falhou", (True, True, 11)),
    ("1 teste falhou", (True, True, 0)),
    ("permiss\u00e3o negada ao escrever", (False, True, None)),
    # Conflitos: nunca somar nem escolher um total.
    ("11 passed\n12 passed", (True, True, None)),
    ("11 passed, 1 failed\n11 passed, 2 failed", (True, True, None)),
    ('{"passed": 11, "failed": 0, "exit_code": 0}\n12 passed',
     (True, True, None)),
    # Repeticao identica nao e conflito.
    ("12 passed\n12 passed", (True, False, 12)),
    # Exit code.
    ("exit code: 1", (False, True, None)),
    ("exit code: 0", (False, False, None)),
    ("12 passed\nexit code: 1", (True, True, 12)),
    ("12 passed\nexit code: 0", (True, False, 12)),
    ("11 passed, 1 failed\nexit code: 0", (True, True, 11)),
    # JSON completo valido e parcial.
    ('{"passed": 11, "failed": 1, "exit_code": 1}', (True, True, 11)),
    ('{"passed": 12, "failed": 0, "exit_code": 0}', (True, False, 12)),
    ('{"passed": 12}', (True, False, 12)),
    ('{"failed": 2}', (True, True, 0)),
    ('{"exit_code": 1}', (False, True, None)),
    ('{"exit_code": 0}', (False, False, None)),
    # JSON invalido: bool, negativo, float, string.
    ('{"passed": true, "failed": 0, "exit_code": 0}',
     (False, False, None)),
    ('{"passed": 12, "failed": false, "exit_code": 0}',
     (False, False, None)),
    ('{"passed": -1, "failed": 0, "exit_code": 0}', (False, False, None)),
    ('{"passed": 12.0, "failed": 0, "exit_code": 0}',
     (False, False, None)),
    ('{"passed": "12", "failed": 0, "exit_code": 0}',
     (False, False, None)),
    ("{passed: 12}", (False, False, None)),
    # Timeout e permissao, sem resumo.
    ("TimeoutExpired: command timed out", (False, True, None)),
    ("timeout apos 120s", (False, True, None)),
    ("Permission denied", (False, True, None)),
    ("PermissionError: [Errno 13]", (False, True, None)),
    # Desconhecido.
    ("", (False, False, None)),
    ("texto qualquer sem recibo", (False, False, None)),
    ("rodei os testes e deu tudo certo", (False, False, None)),
])
def test_parse_receipt(text, expected):
    assert parse_receipt(text) == expected


def test_parse_receipt_numero_com_5000_digitos_sem_excecao():
    # Alem do limite de conversao int<->str do CPython: entrada
    # desconhecida, nunca excecao nem total inventado.
    assert parse_receipt("9" * 5000 + " passed") == (False, False, None)
    assert parse_receipt("exit code: " + "9" * 5000) == (False, False, None)


def test_parse_receipt_json_muito_profundo_sem_excecao():
    deep = '{"a": ' * 5000 + "1" + "}" * 5000
    assert parse_receipt(deep) == (False, False, None)
    deep_receipt = ('{"passed": ' + '{"a": ' * 5000 + "1"
                    + "}" * 5000 + "}")
    assert parse_receipt(deep_receipt) == (False, False, None)


# --- Adversariais (sexta rodada) ---

def test_sobrescritos_5000_apos_nfkd_sem_value_error():
    # NFKD converte o sobrescrito em digito ASCII depois da guarda de
    # tamanho/digitos do texto original: nao pode lancar ValueError na
    # conversao int de 5000 digitos nem inventar total.
    text = "\u00b2" * 5000 + " passed"
    assert parse_receipt(text) == (False, False, None)
    assert parse_details(text) == (False, False, None, None, None)
    assert parse_receipt("exit code: " + "\u00b2" * 5000) == (
        False, False, None)


@pytest.mark.parametrize("text", [
    '{"passed": 12, "passed": 0, "failed": 0, "exit_code": 0}',
    '{"passed": 0, "passed": 12, "failed": 0, "exit_code": 0}',
    '{"passed": 12, "failed": 1, "failed": 0, "exit_code": 0}',
    '{"passed": 12, "failed": 0, "skipped": 1, "skipped": 0}',
    '{"passed": 12, "exit_code": 1, "exit_code": 0}',
])
def test_json_chave_repetida_desconhecido(text):
    # Nunca escolher a ultima ocorrencia de uma chave repetida.
    assert parse_receipt(text) == (False, False, None)
    assert parse_details(text) == (False, False, None, None, None)


@pytest.mark.parametrize("text", [
    '{"passed": 12, "failed": 0, "exit_code": 0}\nlixo qualquer',
    '{"passed": 12, "failed": 0, "exit_code": 0}\ntudo certo por aqui',
    '{"passed": 12}\nrodei e passou',
])
def test_json_seguido_de_lixo_nao_valida_sucesso(text):
    assert parse_receipt(text) == (False, False, None)
    assert parse_details(text) == (False, False, None, None, None)


def test_json_seguido_de_resumo_ou_exit_continua_valido():
    assert parse_receipt(
        '{"passed": 12, "failed": 0, "exit_code": 0}\n12 passed'
    ) == (True, False, 12)
    assert parse_details(
        '{"passed": 12, "failed": 0, "exit_code": 0}\nexit code: 1'
    ) == (True, True, 12, None, 0)


def test_nome_test_timeout_nao_e_timeout_real():
    text = "test_timeout.py::test_ok PASSED\n12 passed"
    assert parse_receipt(text) == (True, False, 12)
    assert parse_details(text) == (True, False, 12, 0, 0)
    # Timeout real continua falha de infraestrutura.
    assert parse_details("12 passed\nTimeoutExpired: command timed out") == (
        True, True, 12, None, 0)
