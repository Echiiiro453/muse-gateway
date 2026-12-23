"""Execute com python -B -X int_max_str_digits=4300 tests/goal_review/sonda_numeros.py ."""
import asyncio
import contextlib
import io
import sys
from unittest.mock import patch
import validar_f1_f4 as v

h = v.h

async def run():
    sys.addaudithook(h.no_network)
    assert sys.get_int_max_str_digits() == 4300
    def extra(n):
        return h.DONE[:-1] + ',"extra":' + n + '}'
    longo = extra('7' * 4301)
    duplo = '{"verdict":"continue",' + longo[1:]
    concluir = ('complete', 1, 1)
    pausar = ('paused', 0, 2)
    casos = [
        ('ok', h.DONE, concluir),
        ('limite', extra('7' * 4300), concluir),
        ('texto', extra('"' + '7' * 4301 + '"'), concluir),
        ('lista', '[' + longo + ']', pausar),
        ('duplicado', duplo, pausar),
        ('falhou', (longo, 'failed'), pausar),
        ('interrompido', (longo, 'interrupted'), pausar),
        ('nan', extra('NaN'), pausar),
        ('infinito', extra('Infinity'), pausar),
        ('menos_infinito', extra('-Infinity'), pausar),
    ]
    total = erros = 0
    with patch.object(h.s, 'MuseClient', h.FakeClient), h.Reviewer() as juiz:
        for nome, entrada, esperado in casos:
            for fmt in ('base', 'obj', 'schema'):
                for stream in (False, True):
                    with contextlib.redirect_stdout(io.StringIO()):
                        obtido = await v.verificar(juiz, fmt, stream, [entrada] * 2)
                    total += 1
                    if obtido != esperado:
                        erros += 1
                        print('FALHA', nome, fmt, stream, obtido, 'esperado', esperado)
    print('NUMEROS', total, 'FALHAS', erros)
    return int(total != 60 or erros != 0)

if __name__ == '__main__':
    try:
        raise SystemExit(asyncio.run(run()))
    finally:
        h.TEMP.cleanup()
