"""ONETAP-01: regressoes do roubo muse2api — One-Tap silencioso,
expiry por cookie no write, wake proativo e gate MUSE_ONETAP_RENEW.

Fakes espelham test_keepalive.py (FakeResp/FakeHTTP sem rede), com
headers Set-Cookie crus e body JSON quando o fluxo nativo precisa.
"""
import io
import os
import time

import pytest

import muse.client as client_mod
from muse.client import (
    MuseClient,
    ONE_TAP_COOKIE,
    DEVICE_COOKIE,
    EPHEMERAL_AUTH_COOKIES,
    SESS_RENEW_THRESHOLD,
    ONETAP_RENEW_THRESHOLD,
    needs_one_tap_renewal,
)

DIA = 86400


# ---------- fakes ----------

class FakeResp:
    def __init__(self, status, cookies=None, headers=None, body=None):
        self.status_code = status
        self.cookies = cookies or {}
        self.headers = headers or {}
        self._body = body if body is not None else {}

    def json(self):
        if isinstance(self._body, bytes):
            raise ValueError("no json")
        return self._body


class FakeHTTP:
    def __init__(self, resp):
        self.resp = resp
        self.headers = {}
        self.cookies = {}
        self.urls = []
        self.posts = []

    def get(self, url, timeout=None):
        self.urls.append(url)
        return self.resp

    def post(self, url, json=None, headers=None, timeout=None,
             allow_redirects=False):
        self.posts.append((url, json, headers))
        return self.resp


class FakeSession:
    """Sessao fresca do renew_one_tap: fila de respostas por POST."""

    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.calls = []  # (path, json, headers, cookies)
        self.headers = {}

    def post(self, url, json=None, headers=None, timeout=None,
             allow_redirects=False, cookies=None):
        from urllib.parse import urlparse
        path = urlparse(url).path
        self.calls.append((path, json, headers or {}, cookies or {}))
        return self.respostas.pop(0)


def make_client(tmp_path, cookie_text=None):
    if cookie_text is None:
        cookie_text = (
            ".muse.ai\tTRUE\t/\tTRUE\t0\thatch_sess\tS1\n"
            f".muse.ai\tTRUE\t/\tTRUE\t{int(time.time()) + 80 * DIA}"
            f"\t{ONE_TAP_COOKIE}\tOT1\n"
            ".muse.ai\tTRUE\t/\tTRUE\t0\thatch_vml\tV1\n"
        )
    p = tmp_path / "cookies.txt"
    p.write_text(cookie_text, encoding="utf-8")
    c = MuseClient(str(p))
    c._ensure_http()
    return c


def nativa(csrf="csrf-1", saved=None, login=None, extra_headers=None):
    """Respostas do fluxo /api/auth/native em ordem."""
    sess_exp = int(time.time()) + 30 * DIA
    ot_exp = int(time.time()) + 90 * DIA
    setc = (
        f"hatch_sess=S2; Max-Age={30 * DIA}; Path=/; Secure; HttpOnly, "
        f"{ONE_TAP_COOKIE}=OT2; Max-Age={90 * DIA}; Path=/; Secure"
    )
    if saved is None:
        saved = [{"saved_account_id": "acct-1",
                  "one_tap_available": True}]
    r_restart = FakeResp(200, body={"csrf_token": csrf,
                                    "saved_accounts": saved},
                         headers=extra_headers or {})
    r_login = FakeResp(200, body=login if login is not None
                       else {"ok": True},
                       headers={"Set-Cookie": setc})
    return FakeSession([r_restart, r_login])


# ---------- needs_one_tap_renewal ----------

def test_needs_sem_one_tap_false():
    assert needs_one_tap_renewal({}, cookies={}) is False
    assert needs_one_tap_renewal({"hatch_sess": time.time() + DIA},
                                 cookies={"hatch_sess": "x"}) is False


def test_needs_thresholds():
    agora = time.time()
    exp = {ONE_TAP_COOKIE: agora + 60 * DIA,
           "hatch_sess": agora + 10 * DIA}
    ck = {ONE_TAP_COOKIE: "ot", "hatch_sess": "s"}
    assert needs_one_tap_renewal(exp, now=agora, cookies=ck) is True
    # sess saudavel, device curto
    exp2 = {ONE_TAP_COOKIE: agora + 60 * DIA,
            "hatch_sess": agora + 40 * DIA,
            DEVICE_COOKIE: agora + 5 * DIA}
    ck2 = {ONE_TAP_COOKIE: "ot", "hatch_sess": "s", DEVICE_COOKIE: "d"}
    assert needs_one_tap_renewal(exp2, now=agora, cookies=ck2) is True
    # one_tap curto (<30d)
    exp3 = {ONE_TAP_COOKIE: agora + 20 * DIA,
            "hatch_sess": agora + 40 * DIA}
    assert needs_one_tap_renewal(exp3, now=agora,
                                 cookies=ck) is True
    # tudo saudavel
    exp4 = {ONE_TAP_COOKIE: agora + 60 * DIA,
            "hatch_sess": agora + 40 * DIA}
    assert needs_one_tap_renewal(exp4, now=agora,
                                 cookies=ck) is False


def test_needs_one_tap_expirado_false():
    agora = time.time()
    exp = {ONE_TAP_COOKIE: agora - 10}
    assert needs_one_tap_renewal(exp, now=agora,
                                 cookies={ONE_TAP_COOKIE: "ot"}) is False


# ---------- cookies_expiry ----------

def test_cookies_expiry_le_e_descarta_zero(tmp_path):
    c = make_client(tmp_path)
    exp = c.cookies_expiry()
    assert exp.get(ONE_TAP_COOKIE, 0) > time.time()
    assert "hatch_sess" not in exp  # expiry 0 (session) nao entra
    assert "hatch_vml" not in exp


# ---------- renew_one_tap ----------

def test_onetap_happy_path(tmp_path, monkeypatch):
    c = make_client(tmp_path)
    sess = nativa()
    monkeypatch.setattr(client_mod.requests, "Session",
                        lambda: sess)
    r = c.renew_one_tap()
    assert r["ok"] is True, r
    # arquivo: hatch_sess NOVO com expiry gravado, one_tap novo
    exp = c.cookies_expiry()
    assert exp.get("hatch_sess", 0) > time.time() + 25 * DIA
    assert exp.get(ONE_TAP_COOKIE, 0) > time.time() + 80 * DIA
    disco = (tmp_path / "cookies.txt").read_text(encoding="utf-8")
    assert "hatch_sess\tS2" in disco
    assert f"{ONE_TAP_COOKIE}\tOT2" in disco
    assert "hatch_vml\tV1" in disco  # preservado
    # efemeros nunca persistem
    for e in EPHEMERAL_AUTH_COOKIES:
        assert f"\t{e}\t" not in disco
    assert c.last_one_tap["ok"] is True
    assert c.last_one_tap["at"] > 0
    # flow jar dos POSTs nativos: sem hatch_sess/hatch_vml, com
    # one_tap; login leva csrf + payload do protocolo
    assert [call[0] for call in sess.calls] == [
        "/api/auth/native/restart",
        "/api/auth/native/one-tap-login"]
    for _path, _json, _headers, flow in sess.calls:
        assert "hatch_sess" not in flow
        assert "hatch_vml" not in flow
        assert flow[ONE_TAP_COOKIE] == "OT1"
    _path, payload, headers, _flow = sess.calls[1]
    assert headers["X-Hatch-CSRF-Token"] == "csrf-1"
    assert payload == {"saved_account_id": "acct-1",
                       "security_key_related_origins": False}


def test_onetap_sem_cookie_dormente(tmp_path):
    p = tmp_path / "cookies.txt"
    p.write_text(".muse.ai\tTRUE\t/\tTRUE\t0\thatch_sess\tS1\n",
                 encoding="utf-8")
    c = MuseClient(str(p))
    c._ensure_http()
    r = c.renew_one_tap()
    assert r["ok"] is False
    assert "sem __Host-hatch_one_tap" in (r["reason"] or "")


def test_onetap_gate_env_zero(tmp_path, monkeypatch):
    c = make_client(tmp_path)
    chamadas = []
    monkeypatch.setenv("MUSE_ONETAP_RENEW", "0")
    # nenhuma sessao pode ser criada
    monkeypatch.setattr(
        client_mod.requests, "Session",
        lambda: (_ for _ in ()).throw(AssertionError("sessao criada")))
    r = c.renew_one_tap()
    assert r["ok"] is False
    assert "desativado" in (r["reason"] or "")
    assert chamadas == []


def test_onetap_2fA_poda_cookie(tmp_path, monkeypatch):
    c = make_client(tmp_path)
    sess = nativa(login={"registration_state": "two_factor_required"})
    monkeypatch.setattr(client_mod.requests, "Session",
                        lambda: sess)
    r = c.renew_one_tap()
    assert r["ok"] is False and r.get("pruned") is True
    assert ONE_TAP_COOKIE not in c._cookies
    disco = (tmp_path / "cookies.txt").read_text(encoding="utf-8")
    assert ONE_TAP_COOKIE not in disco
    assert c.last_one_tap["pruned"] is True


def test_renew_401_onetap_retry(tmp_path, monkeypatch):
    # 1o GET 401 -> one-tap -> 2o GET 200
    c = make_client(tmp_path)
    respostas = [FakeResp(401),
                 FakeResp(200, cookies={"hatch_vml": "V2"})]
    class HTTP401(FakeHTTP):
        i = 0
        def get(self, url, timeout=None):
            HTTP401.i += 1
            return respostas[min(HTTP401.i - 1, len(respostas) - 1)]
    c._http = HTTP401(None)
    ok = []
    monkeypatch.setattr(c, "renew_one_tap",
                        lambda: ok.append(1) or {"ok": True})
    status, mudou = c.renew_session_cookies()
    assert status == 200
    assert len(ok) == 1


def test_renew_sem_onetap_401_segue_direto(tmp_path, monkeypatch):
    # 401 sem one_tap no jar: nenhum one-tap (comportamento antigo)
    p = tmp_path / "cookies.txt"
    p.write_text(".muse.ai\tTRUE\t/\tTRUE\t0\thatch_sess\tS1\n",
                 encoding="utf-8")
    c = MuseClient(str(p))
    c._ensure_http()
    c._http = FakeHTTP(FakeResp(401))
    chamou = []
    monkeypatch.setattr(c, "renew_one_tap",
                        lambda: chamou.append(1) or {"ok": True})
    status, mudou = c.renew_session_cookies()
    assert status == 401
    assert chamou == []


def test_renew_wake_proativo(tmp_path, monkeypatch):
    c = make_client(tmp_path)
    c._http = FakeHTTP(FakeResp(200, cookies={},
                                body={"status": "assigned",
                                      "vm_id": "vm-9",
                                      "vm_state": "SUSPENDED"}))
    wakes = []
    monkeypatch.setattr(c, "_api",
                        lambda meth, path, payload, retries=0:
                        wakes.append((path, payload)))
    status, _ = c.renew_session_cookies()
    assert status == 200
    assert len(wakes) == 1
    path, payload = wakes[0]
    assert path == "/api/hatch/vm/wake"
    assert payload["vm_id"] == "vm-9"
    assert payload["retry_count"] == 0
    assert c.last_session_info["vm_state"] == "SUSPENDED"


def test_renew_running_nao_wake(tmp_path, monkeypatch):
    c = make_client(tmp_path)
    c._http = FakeHTTP(FakeResp(200, cookies={},
                                body={"status": "assigned",
                                      "vm_id": "vm-9",
                                      "vm_state": "RUNNING"}))
    wakes = []
    monkeypatch.setattr(c, "_api",
                        lambda meth, path, payload, retries=0:
                        wakes.append(path))
    c.renew_session_cookies()
    assert wakes == []


def test_write_expiras_atualiza_campo(tmp_path):
    # write_cookies_atomic com expiries grava campo Netscape 5
    p = tmp_path / "cookies.txt"
    p.write_text(".muse.ai\tTRUE\t/\tTRUE\t0\tsess\tOLD\n",
                 encoding="utf-8")
    exp_novo = int(time.time()) + 48 * 3600
    mudou = client_mod.write_cookies_atomic(
        str(p), {"sess": "NEW"}, domain="muse.ai",
        expiries={"sess": exp_novo})
    assert mudou is True
    linha = [l for l in p.read_text(encoding="utf-8").splitlines()
             if "\tsess\t" in l][0]
    assert linha.split("\t")[4] == str(exp_novo)
    # e o load mantem o cookie vivo (nao descarta)
    assert client_mod.load_cookies(str(p), "muse.ai") == {"sess": "NEW"}


# ---------- gaps da spec: fallback, prune estreito, integracao ----------

def test_needs_sem_sess_e_sess_sem_expiry():
    agora = time.time()
    exp = {ONE_TAP_COOKIE: agora + 60 * DIA}
    # sem hatch_sess (nem expiry nem presenca): dispara
    assert needs_one_tap_renewal(exp, now=agora) is True
    # hatch_sess presente mas expiry 0 (fora de exp): nao confunde
    # com ausente e nao dispara so por isso
    ck = {ONE_TAP_COOKIE: "ot", "hatch_sess": "s"}
    assert needs_one_tap_renewal(exp, now=agora, cookies=ck) is False


def test_onetap_saved_accounts_fallback_e_efemero(tmp_path, monkeypatch):
    c = make_client(tmp_path)
    setc = f"hatch_sess=S2; Max-Age={30 * DIA}; Path=/; Secure"
    sess = FakeSession([
        FakeResp(200, body={"csrf_token": "csrf-9",
                            "saved_accounts": []},
                 headers={"Set-Cookie":
                          "hatch_native_auth_csrf=EPH1; Path=/; Secure"}),
        FakeResp(200, body={"saved_accounts": [
            {"saved_account_id": "morta", "one_tap_available": False},
            {"saved_account_id": "acct-2"}]},
            cookies={"hatch_native_auth_temp": "EPH2"}),
        FakeResp(200, body={"ok": True}, headers={"Set-Cookie": setc}),
    ])
    monkeypatch.setattr(client_mod.requests, "Session", lambda: sess)
    r = c.renew_one_tap()
    assert r["ok"] is True, r
    assert [call[0] for call in sess.calls] == [
        "/api/auth/native/restart",
        "/api/auth/native/saved-accounts",
        "/api/auth/native/one-tap-login"]
    # efemero colhido entra no flow do handshake seguinte...
    assert sess.calls[1][3]["hatch_native_auth_csrf"] == "EPH1"
    assert sess.calls[2][1]["saved_account_id"] == "acct-2"
    # ...mas nunca persiste no arquivo
    disco = (tmp_path / "cookies.txt").read_text(encoding="utf-8")
    assert "hatch_sess\tS2" in disco
    assert "hatch_vml\tV1" in disco
    for e in EPHEMERAL_AUTH_COOKIES:
        assert f"\t{e}\t" not in disco


@pytest.mark.parametrize("login", [
    {"one_tap": "unavailable", "reason": "nonce"},
    {"reactivation_required": True},
])
def test_onetap_auth_definitiva_poda(tmp_path, monkeypatch, login):
    c = make_client(tmp_path)
    sess = nativa(login=login)
    monkeypatch.setattr(client_mod.requests, "Session", lambda: sess)
    r = c.renew_one_tap()
    assert r["ok"] is False and r.get("pruned") is True
    assert r["at"] > 0
    assert ONE_TAP_COOKIE not in c._cookies
    disco = (tmp_path / "cookies.txt").read_text(encoding="utf-8")
    assert ONE_TAP_COOKIE not in disco
    assert "hatch_sess\tS1" in disco  # sess atual intacto
    assert "hatch_vml\tV1" in disco


def test_onetap_sem_candidato_e_http500_nao_podam(tmp_path, monkeypatch):
    c = make_client(tmp_path)
    sess = nativa(saved=[{"saved_account_id": "morta",
                          "one_tap_available": False}])
    monkeypatch.setattr(client_mod.requests, "Session", lambda: sess)
    r = c.renew_one_tap()
    assert r["ok"] is False and not r.get("pruned")
    assert c._cookies[ONE_TAP_COOKIE] == "OT1"
    # login HTTP 500 (transitorio) tambem nao poda
    sess2 = FakeSession([
        FakeResp(200, body={"csrf_token": "c",
                            "saved_accounts": [
                                {"saved_account_id": "a"}]}),
        FakeResp(500, body=b"erro"),
    ])
    monkeypatch.setattr(client_mod.requests, "Session", lambda: sess2)
    r = c.renew_one_tap()
    assert r["ok"] is False and not r.get("pruned")
    assert c._cookies[ONE_TAP_COOKIE] == "OT1"
    disco = (tmp_path / "cookies.txt").read_text(encoding="utf-8")
    assert f"{ONE_TAP_COOKIE}\tOT1" in disco


def _client_sess_curto(tmp_path):
    agora = int(time.time())
    return make_client(tmp_path, (
        f".muse.ai\tTRUE\t/\tTRUE\t{agora + 10 * DIA}"
        "\thatch_sess\tS1\n"
        f".muse.ai\tTRUE\t/\tTRUE\t{agora + 80 * DIA}"
        f"\t{ONE_TAP_COOKIE}\tOT1\n"
        ".muse.ai\tTRUE\t/\tTRUE\t0\thatch_vml\tV1\n"))


def test_renew_proativo_antes_do_get(tmp_path, monkeypatch):
    c = _client_sess_curto(tmp_path)
    c._http = FakeHTTP(FakeResp(200, cookies={}))
    ordem = []
    monkeypatch.setattr(c, "renew_one_tap",
                        lambda: ordem.append("onetap") or {"ok": True})
    status, _ = c.renew_session_cookies()
    assert status == 200
    assert ordem == ["onetap"]


def test_renew_proativo_falhou_401_nao_repete(tmp_path, monkeypatch):
    c = _client_sess_curto(tmp_path)
    c._http = FakeHTTP(FakeResp(401))
    tentativas = []
    monkeypatch.setattr(c, "renew_one_tap",
                        lambda: tentativas.append(1) or {"ok": False})
    status, _ = c.renew_session_cookies()
    assert status == 401
    assert len(tentativas) == 1  # uma tentativa por keepalive


def test_renew_gate_zero_sem_onetap_no_401(tmp_path, monkeypatch):
    c = _client_sess_curto(tmp_path)
    c._http = FakeHTTP(FakeResp(401))
    monkeypatch.setenv("MUSE_ONETAP_RENEW", "0")
    tentativas = []
    monkeypatch.setattr(c, "renew_one_tap",
                        lambda: tentativas.append(1) or {"ok": True})
    status, _ = c.renew_session_cookies()
    assert status == 401
    assert tentativas == []


def test_healthz_keepalive_onetap_e_session(monkeypatch):
    import asyncio
    from contextlib import asynccontextmanager
    import server

    class PoolClient:
        _vm_id = "vm-pool"
        ws = None
        last_one_tap = None
        last_session_info = None

        async def request(self, method, path, timeout=None):
            return 200, b"{}"

    class KeepaliveClient:
        last_one_tap = {"at": 123.0, "ok": True, "reason": None}
        last_session_info = {"vm_id": "vm-123456789",
                             "vm_state": "RUNNING", "at": 124.0}

    entry = server.PoolEntry("__control__", PoolClient(), None, None,
                             sticky=True)

    class FakePool:
        def stats(self):
            return {"entries": 1}

        @asynccontextmanager
        async def acquire(self, key):
            yield entry

    monkeypatch.setitem(server.state, "pool", FakePool())
    monkeypatch.setitem(server.state, "session", "auto")
    monkeypatch.setitem(server.state, "keepalive_client",
                        KeepaliveClient())
    out = asyncio.run(server.healthz())
    assert out["ok"] is True
    # fonte e o keepalive_client dedicado, nao o client do pool
    assert out["keepalive"]["onetap"]["ok"] is True
    assert out["keepalive"]["session"] == {
        "vm_state": "RUNNING", "vm_id": "vm-12345"}
