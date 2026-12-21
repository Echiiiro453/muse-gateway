"""Unitario de _review_request e _review_verdict_final (GOAL-REVIEW).

Endurecimento 21/12: so roles user/system contam (eco do marcador numa
resposta do ASSISTANT nao bufferiza turno normal), protocolo anthropic
(/v1/messages) tambem detectado, e o veredito bufferizado sai como
objeto unico quando o texto contem um (prioridade 1 do pacote) — prosa
pura/fragmento quebrado seguem intactos ao juiz.
"""
import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

JUDGE = "You are now the reviewer. Decida o veredito do objetivo."


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.pop("MUSE_REVIEW_BUFFER", None)
        os.environ["MUSE_STATE_DIR"] = tempfile.mkdtemp(
            prefix="review-detect-")
        os.environ["MUSE_KEEPALIVE_S"] = "0"
        os.environ["MUSE_WATCHDOG_S"] = "0"
        import server
        importlib.reload(server)
        cls.server = server


class TestReviewRequest(Base):
    def test_openai_user_ultima(self):
        body = {"messages": [
            {"role": "user", "content": "estado do objetivo"},
            {"role": "user", "content": JUDGE}]}
        self.assertTrue(self.server._review_request(body, "openai"))

    def test_openai_multimodal(self):
        body = {"messages": [{"role": "user", "content": [
            {"type": "text", "text": JUDGE}]}]}
        self.assertTrue(self.server._review_request(body, "openai"))

    def test_openai_system_role(self):
        body = {"messages": [
            {"role": "system", "content": JUDGE},
            {"role": "user", "content": "estado"}]}
        self.assertTrue(self.server._review_request(body, "openai"))

    def test_openai_echo_assistant_nao_detecta(self):
        # objetivo que CITA o prompt do juiz numa resposta do assistante:
        # turno normal do agente nao pode ser bufferizado (falso positivo)
        body = {"messages": [
            {"role": "user", "content": "explique o judge do goal"},
            {"role": "assistant", "content": "o judge diz: " + JUDGE}]}
        self.assertFalse(self.server._review_request(body, "openai"))

    def test_openai_fora_da_janela_de_4(self):
        body = {"messages": [{"role": "user", "content": JUDGE}] + [
            {"role": "user", "content": f"mensagem {i}"}
            for i in range(4)]}
        self.assertFalse(self.server._review_request(body, "openai"))

    def test_openai_sem_marker(self):
        body = {"messages": [{"role": "user", "content": "revisa isso"}]}
        self.assertFalse(self.server._review_request(body, "openai"))

    def test_anthropic_system_e_mensagens(self):
        self.assertTrue(self.server._review_request(
            {"system": JUDGE, "messages": []}, "anthropic"))
        self.assertTrue(self.server._review_request(
            {"system": "outro", "messages": [
                {"role": "user", "content": [
                    {"type": "text", "text": JUDGE}]}]}, "anthropic"))

    def test_anthropic_echo_assistant_nao_detecta(self):
        self.assertFalse(self.server._review_request(
            {"system": None, "messages": [
                {"role": "assistant", "content": JUDGE}]}, "anthropic"))

    def test_guardas_de_entrada(self):
        self.assertFalse(self.server._review_request("nao-dict", "openai"))
        self.assertFalse(self.server._review_request(
            {"messages": [{"role": "user", "content": JUDGE}]}, "grpc"))


class TestReviewVerdictFinal(Base):
    def test_objeto_unico_passa_intacto(self):
        obj = '{"verdict":"continue","reason":"Falta verificar o teste."}'
        self.assertEqual(self.server._review_verdict_final(obj), obj)

    def test_prose_e_cercas_viram_objeto(self):
        texto = '```json\n{"verdict":"done","reason":"ok"}\n```'
        self.assertEqual(self.server._review_verdict_final(texto),
                         '{"verdict":"done","reason":"ok"}')

    def test_dois_objetos_vira_o_ultimo(self):
        texto = ('{"verdict":"done","reason":"a"}\n'
                 '{"verdict":"continue","reason":"b"}')
        self.assertEqual(self.server._review_verdict_final(texto),
                         '{"verdict":"continue","reason":"b"}')

    def test_fragmento_quebrado_vira_original(self):
        frag = '{"verdict":"continue","reason":"Ainda falta ver'
        self.assertEqual(self.server._review_verdict_final(frag), frag)

    def test_prosa_pura_vira_original(self):
        prosa = "Nao consegui decidir sem a saida do teste."
        self.assertEqual(self.server._review_verdict_final(prosa), prosa)


if __name__ == "__main__":
    unittest.main()
