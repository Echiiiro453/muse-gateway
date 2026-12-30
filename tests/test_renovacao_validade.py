"""Renovação offline. Todos os dados são sintéticos, sem acesso ao Muse."""
import time
from email.utils import formatdate

import pytest

import muse.client as mc
from test_keepalive import montar_transporte
from test_onetap import make_client, nativa, DIA, ONE_TAP_COOKIE


def linha(exp, valor="S1", nome="hatch_sess"):
    return f"#HttpOnly_.muse.ai\tTRUE\t/\tTRUE\t{exp}\t{nome}\t{valor}\n"


@pytest.fixture
def agora(monkeypatch):
    monkeypatch.setenv("MUSE_ONETAP_RENEW", "1")
    return int(time.time())


@pytest.mark.parametrize("modo", ["max-age", "expires", "encurtar", "de-sessao"])
def test_so_prazo(tmp_path, agora, modo):
    antigo = 0 if modo == "de-sessao" else agora + 600
    novo = agora + (120 if modo == "encurtar" else DIA)
    c = make_client(tmp_path, linha(antigo))
    atributo = ("Max-Age=86400" if modo == "max-age" else
                "Expires=" + formatdate(novo, usegmt=True))
    montar_transporte(c, ["hatch_sess=S1; Path=/; Secure; " + atributo])
    assert c.renew_session_cookies() == (200, True)
    exp = c.cookies_expiry()["hatch_sess"]
    assert novo <= exp <= novo + (5 if modo == "max-age" else 0)
    assert (tmp_path / "cookies.txt").read_text(encoding="utf-8") == linha(exp)


def test_reabre_apos_prazo_antigo(tmp_path, agora, monkeypatch):
    c = make_client(tmp_path, linha(agora + 60))
    montar_transporte(c, ["hatch_sess=S1; Max-Age=86400; Path=/; Secure"])
    c.renew_session_cookies()
    monkeypatch.setattr(mc.time, "time", lambda: agora + 90)
    outro = mc.MuseClient(str(tmp_path / "cookies.txt"))
    outro._ensure_http()
    assert outro._cookies.get("hatch_sess") == "S1"


def test_onetap_so_prazo(tmp_path, agora, monkeypatch):
    c = make_client(tmp_path, linha(agora + 60) + linha(agora + DIA, "OT1", ONE_TAP_COOKIE))
    fake = nativa()
    fake.respostas[-1].headers["Set-Cookie"] = (
        f"hatch_sess=S1; Max-Age={30*DIA}; Path=/; Secure, "
        f"{ONE_TAP_COOKIE}=OT1; Max-Age={90*DIA}; Path=/; Secure")
    monkeypatch.setattr(mc.requests, "Session", lambda: fake)
    assert c.renew_one_tap()["ok"]
    assert c.cookies_expiry()["hatch_sess"] >= agora + 30*DIA
    assert c.cookies_expiry()[ONE_TAP_COOKIE] >= agora + 90*DIA


def test_onetap_sessao_antiga_expirada(tmp_path, agora, monkeypatch):
    c = make_client(tmp_path, linha(agora - 60) + linha(agora + 80*DIA, "OT1", ONE_TAP_COOKIE))
    assert "hatch_sess" not in c._cookies
    fake = nativa()
    monkeypatch.setattr(mc.requests, "Session", lambda: fake)
    assert c.renew_one_tap()["ok"]
    assert c._cookies.get("hatch_sess") == "S2"
    assert mc.load_cookies(str(tmp_path / "cookies.txt"))["hatch_sess"] == "S2"
    assert all("hatch_sess" not in call[3] for call in fake.calls)


def test_prazo_identico_sem_escrita(tmp_path, agora, monkeypatch):
    c = make_client(tmp_path, linha(agora + DIA))
    montar_transporte(c, ["hatch_sess=S1; Path=/; Expires=" + formatdate(agora + DIA, usegmt=True)])
    monkeypatch.setattr(mc.os, "replace", lambda *args: pytest.fail("escrita desnecessária"))
    assert c.renew_session_cookies() == (200, False)


def test_troca_concorrente_so_prazo(tmp_path, agora, monkeypatch):
    c = make_client(tmp_path, linha(agora + DIA))
    montar_transporte(c, ["hatch_sess=S1; Max-Age=3600; Path=/"])
    get = c._renew_get

    def concorrente():
        mc.write_cookies_atomic(str(tmp_path / "cookies.txt"), {"hatch_sess": "S1"},
                                expiries={"hatch_sess": agora + 2 * DIA})
        return get()

    monkeypatch.setattr(c, "_renew_get", concorrente)
    c.renew_session_cookies()
    assert c.cookies_expiry()["hatch_sess"] == agora + 2 * DIA


def test_remocao_explicita(tmp_path, agora):
    c = make_client(tmp_path, linha(agora + DIA))
    montar_transporte(c, ["hatch_sess=S1; Max-Age=0; Path=/; Secure"])
    assert c.renew_session_cookies() == (200, True)
    assert "hatch_sess" not in mc.load_cookies(str(tmp_path / "cookies.txt"))


def test_onetap_disco_ocupado_conserva_estado(tmp_path, agora, monkeypatch):
    c = make_client(tmp_path)
    fake = nativa()
    monkeypatch.setattr(mc.requests, "Session", lambda: fake)

    def falha(*args, **kwargs):
        raise PermissionError("simulado")

    monkeypatch.setattr(mc, "write_cookies_atomic", falha)
    assert not c.renew_one_tap()["ok"]
    assert c._cookies == mc.load_cookies(str(tmp_path / "cookies.txt"))


def test_onetap_login_concorrente_nao_declara_sucesso(tmp_path, agora, monkeypatch):
    c = make_client(tmp_path, linha(agora - 5) + linha(agora + 80*DIA, "OT1", ONE_TAP_COOKIE))
    fake = nativa()
    monkeypatch.setattr(mc.requests, "Session", lambda: fake)
    post = fake.post

    def durante(*args, **kwargs):
        if len(fake.calls) == 1:
            mc.write_cookies_atomic(str(tmp_path / "cookies.txt"),
                                    {"hatch_sess": "EXTERNO", ONE_TAP_COOKIE: "EXTERNO_OT"},
                                    expiries={"hatch_sess": agora + DIA})
        return post(*args, **kwargs)

    monkeypatch.setattr(fake, "post", durante)
    assert not c.renew_one_tap()["ok"]
    assert c._cookies["hatch_sess"] == "EXTERNO"
    assert c._cookies[ONE_TAP_COOKIE] == "EXTERNO_OT"


def test_retry_401_sessao_rotacionada(tmp_path, agora, monkeypatch):
    from test_onetap import FakeResp

    c = make_client(tmp_path)
    fake = nativa()
    monkeypatch.setattr(mc.requests, "Session", lambda: fake)
    respostas = iter([FakeResp(401), FakeResp(200, headers={
        "Set-Cookie": "hatch_sess=S3; Max-Age=86400; Path=/; Secure"})])
    monkeypatch.setattr(c, "_renew_get", lambda: next(respostas))
    assert c.renew_session_cookies() == (200, True)
    assert len(fake.calls) == 2
    assert c._cookies["hatch_sess"] == "S3"


def test_onetap_validade_concorrente(tmp_path, agora, monkeypatch):
    c = make_client(tmp_path)
    fake = nativa()
    fake.respostas[-1].headers["Set-Cookie"] = "hatch_sess=S1; Max-Age=86400; Path=/; Secure"
    monkeypatch.setattr(mc.requests, "Session", lambda: fake)
    post = fake.post

    def durante(*args, **kwargs):
        if len(fake.calls) == 1:
            mc.write_cookies_atomic(str(tmp_path / "cookies.txt"), {"hatch_sess": "S1"},
                                    expiries={"hatch_sess": agora + 120})
        return post(*args, **kwargs)

    monkeypatch.setattr(fake, "post", durante)
    assert not c.renew_one_tap()["ok"]
    assert c.cookies_expiry()["hatch_sess"] == agora + 120


def test_login_durante_onetap_nao_mistura_sessoes(tmp_path, agora, monkeypatch):
    c = make_client(tmp_path)
    fake = nativa()
    monkeypatch.setattr(mc.requests, "Session", lambda: fake)
    post = fake.post

    def durante(*args, **kwargs):
        if len(fake.calls) == 1:
            mc.write_cookies_atomic(str(tmp_path / "cookies.txt"),
                                    {"hatch_sess": "NOVA_SESSAO"})
        return post(*args, **kwargs)

    monkeypatch.setattr(fake, "post", durante)
    c.renew_one_tap()
    disco = mc.load_cookies(str(tmp_path / "cookies.txt"))
    assert disco["hatch_sess"] == "NOVA_SESSAO"
    assert disco[ONE_TAP_COOKIE] == "OT1"


@pytest.mark.parametrize("login", [
    {"one_tap": "unavailable"},
    {"registration_state": "two_factor_required"},
    {"reactivation_required": True},
])
@pytest.mark.parametrize("nome,valor", [
    (ONE_TAP_COOKIE, "OT1"),  # só a validade mudou
    ("hatch_sess", "NOVA_SESSAO"),
])
def test_poda_preserva_renovacao_concorrente(tmp_path, agora, monkeypatch,
                                            login, nome, valor):
    c = make_client(tmp_path)
    fake = nativa(login=login)
    monkeypatch.setattr(mc.requests, "Session", lambda: fake)
    post = fake.post
    path = str(tmp_path / "cookies.txt")
    prazo = agora + 180 * DIA

    def durante(*args, **kwargs):
        if len(fake.calls) == 1:
            assert mc.write_cookies_atomic(path, {nome: valor},
                                           expiries={nome: prazo})
        return post(*args, **kwargs)

    monkeypatch.setattr(fake, "post", durante)
    resultado = c.renew_one_tap()
    assert len(fake.calls) == 2
    assert resultado["ok"] is False
    assert mc.load_cookies(path)[ONE_TAP_COOKIE] == "OT1"
    assert c._cookies == mc.load_cookies(path)
    assert c._cookies[nome] == valor
    assert c.cookies_expiry()[nome] == prazo
    assert resultado["pruned"] is False
    assert c.last_one_tap["pruned"] is False


def test_poda_sem_escrita_nao_confirma_remocao(tmp_path, agora, monkeypatch):
    c = make_client(tmp_path)
    fake = nativa(login={"registration_state": "two_factor_required"})
    monkeypatch.setattr(mc.requests, "Session", lambda: fake)

    def falha(*args, **kwargs):
        raise PermissionError("simulado")

    monkeypatch.setattr(mc, "write_cookies_atomic", falha)
    resultado = c.renew_one_tap()
    assert resultado["ok"] is False
    assert resultado["pruned"] is False
    assert c._cookies[ONE_TAP_COOKIE] == "OT1"
    assert c._cookies == mc.load_cookies(str(tmp_path / "cookies.txt"))
