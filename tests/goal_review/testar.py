"""Teste local do /goal sobre o Muse Gateway (vendido de muse-testes-goal).

Origem: pacote muse-testes-goal (21/12) que reproduziu o aviso
"The goal reviewer gave no usable verdict" do plugin goal do OpenCode
v2.6.6 contra o gateway 26c066b. Vendido como regressao de CI com as
expectativas atualizadas para o POS-FIX (GOAL-REVIEW: review_buffer):
partial_changed com stream agora CONTINUA de primeira (antes pausava
apos 2 avaliacoes) e o texto entregue ao revisor e sempre o objeto
unico recuperado, sem o fragmento interrompido concatenado.
POS-FIX v2 (21/12, endurecimento): o veredito bufferizado sai com o
CONTRATO validado (verdict/reason/next_step; dois objetos CONTRADITORIOS
sao ambiguous — o texto original segue ao juiz, que usa a tentativa 2
dele) e invokes emitidos no pedido de revisao sao BLOQUEADOS e
REJEITADOS ao backend (o juiz nao executa ferramentas; a avaliacao
termina em 1 geracao, salvo recuperacao pelo orcamento unico).
POS-FIX v3 (21/12, auditoria cc2b235): overflow entrega NOTA fixa sem
JSON (A1 — prefixo truncado com objeto completo era aceitavel pelo
parser do revisor e concluia o goal), next_step:null e invalido como
no decoder de referencia (A4), o detector de revisao usa posicao/
estrutura estrita — ultima mensagem user/system abrindo com o marcador
(A6: citacao literal e eco historico sao falsos positivos, cobertos
pelos casos fp_*) e o ledger de evidencias da conversa re-envia tool
results ao juiz em contexto longo/compactado (A5 — long_context_valid
EXIGE a evidencia, evidence_after_compaction prova a retencao).
Python 3.11+ e Node 23.6+. Uso: python testar.py RAIZ_DO_MUSE_GATEWAY.
Nenhuma conta, dispositivo ou servico externo e necessario.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import httpx
sys.dont_write_bytecode=True

HERE = Path(__file__).resolve().parent
PROJECT = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else HERE.parents[1]
if not (PROJECT/"server.py").is_file():
    raise SystemExit("Informe a pasta do muse-gateway que contem server.py.")
if not shutil.which("node"):
    raise SystemExit("Este teste usa Node.js 24 para executar os trechos TypeScript.")
if not __debug__:
    raise SystemExit("Execute o teste sem -O para habilitar as verificacoes.")
# Mantenha todos os arquivos do gateway dentro de um diretorio temporario.
TEMP=tempfile.TemporaryDirectory(prefix="goal-muse-")
ST=Path(TEMP.name)
for k in list(os.environ):
    if k.startswith("MUSE_"): os.environ.pop(k)
os.environ.update(MUSE_STATE_DIR=str(ST),MUSE_KEEPALIVE_S="0", MUSE_WATCHDOG_S="0",
                  MUSE_RATE_LIMIT_RPM="0", MUSE_PRESENCE="0")
sys.path.insert(0,str(PROJECT))
import server as s
assert Path(s.__file__).resolve()==PROJECT/"server.py"
assert s.SESSIONS_FILE.parent.resolve()==ST.resolve()
assert s.NODES_FILE.parent.resolve()==ST.resolve()
assert s._journal_path().parent.resolve()==ST.resolve()
SRC_HASH=hashlib.sha256(Path(s.__file__).read_bytes().replace(b"\r\n",b"\n")).hexdigest()
OBJ="Conferir se a soma no teste local foi validada."
KICK=(HERE/"kickoff.txt").read_text(encoding="utf-8").replace("${objective}",OBJ)
PRE=[dict(role="system",content="Confira o teste local usando as evidências fornecidas."),
     dict(role="user",content=KICK)]
TOOL={"type":"function","function":{"name":"read_demo","description":"Read simulated result",
      "parameters":{"type":"object","properties":{},"additionalProperties":False}}}
ERR="Encontrei um problema ao responder. Tente novamente."
TWIN="X"*len(ERR)
VALID52='{"verdict":"continue","reason":"Falta testar soma."}'
assert len(VALID52)==len(ERR)==52
BROKEN='{"verdict":"continue","reason":"Ainda falta ver'
ALIGNED='{"verdict":"continue","reason":"Falta verif'
PAUSE="The goal reviewer gave no usable verdict"
DONE='{"verdict":"done","reason":"A saída do teste confirma 2 + 2 = 4."}'
CONT='{"verdict":"continue","reason":"Falta verificar o teste.","next_step":"Ler o resultado."}'
# A1: teto que corta DEPOIS do objeto "done" completo e ANTES da
# correcao "continue" (exatamente o furo reproduzido na auditoria)
DONE_TAIL=DONE+"\n\n   "+CONT
CAP_COMPLETE=len(DONE)+5
WAIT='{"verdict":"wait","reason":"Aguardando o teste."}'
BLOCK='{"verdict":"blocked","reason":"Falta um arquivo do usuário."}'
PAUSED='{"verdict":"paused","reason":"O usuário pediu pausa."}'
RAW_TOOL="<backend-invoke>"
SCHEMA={"type":"json_schema","json_schema":{"name":"review","strict":True,
    "schema":{"type":"object","properties":{"verdict":{"type":"string",
    "enum":["done","continue","blocked","wait","paused"]},"reason":{"type":"string"},
    "next_step":{"type":"string"}},"required":["verdict","reason"],"additionalProperties":False}}}
def no_network(event,args):
    if event in ("socket.connect","socket.getaddrinfo","socket.bind"):
        raise AssertionError("A suite nao deve acessar a rede nem abrir portas")
class Model:
    def __init__(self):
        self.queue=[]; self.calls=[]; self.notifications=[]
        self.connections=0; self.opened=0; self.continued=0; self.invoke_count=0
    def feed(self,*answers):
        assert not self.queue, self.queue
        self.queue.extend(answers)

class FakeClient:
    """Unico adaptador do lado Muse. Emite eventos de texto ou de ferramenta inerte."""
    def __init__(self,*args,**kwargs):
        self.m=s.state["script"]
        self.m.connections+=1
        self.index=self.m.connections
        self._reg_lock=asyncio.Lock()
        self._gen=1; self._reg_gen=0; self._reg_commands=[]
        self._closed=False; self.ws=SimpleNamespace(open=True)
    async def connect(self): pass
    async def close(self): self._closed=True; self.ws.open=False
    async def open_session(self):
        self.m.opened+=1
        return "local-%03d"%self.m.opened
    def forget_session(self,sid): pass
    async def _register_device_commands_impl(self,commands,**kwargs): return {}
    async def invoke_result(self,inv_id,body,*args,**kwargs):
        # G10 (regra 4): registra a RESPOSTA entregue ao backend, nao so
        # o id — a rejeicao de invoke bloqueado (ok=False + review_forbidden)
        # tem de ser conferida como entrega real, nao como ausencia.
        self.m.notifications.append(dict(invoke_id=inv_id,ok=body is not None,
                                         error=kwargs.get("error")))
    async def _cancel_chat(self,sid): pass
    async def chat(self,sid,prompt,items=None):
        async for ev in self.events(sid,prompt,"chat"): yield ev
    async def continue_turn(self,sid,results,pre_text=""):
        assert len(results)==1
        self.m.continued+=1
        async for ev in self.events(sid,"","continuation"): yield ev
    async def events(self,sid,prompt,mode):
        if not self.m.queue:
            raise AssertionError("Geracao adicional sem resposta programada: "+prompt[:100])
        value=self.m.queue.pop(0)
        self.m.calls.append(dict(sid=sid,connection=self.index,mode=mode,
            event=("tool" if value==RAW_TOOL else "transport_error" if value=="<transport-error>" else
                   value[1] if isinstance(value,tuple) else "completed"),
            scripted_text=(value[0] if isinstance(value,tuple) else value if value not in (RAW_TOOL,"<transport-error>") else None),
            tools=len(self._reg_commands or []),discipline=s.AGENT_DISCIPLINE in prompt,
            reminder=s.TURN_REMINDER in prompt,review="You are now the reviewer" in prompt,
            evidence="PROVA_SOMA_4" in prompt,ledger="evidence ledger" in prompt,
            prompt_chars=len(prompt)))
        def ev(event,**fields):
            return dict(type="event",event=event,payload=dict(session_id=sid,**fields))
        if value==RAW_TOOL:
            self.m.invoke_count+=1
            yield ev("client.invoke",invoke_id="demo-%03d"%self.m.invoke_count,
                     command_id="read_demo",params_json="{}")
            return
        if value=="<transport-error>": raise s.MuseError("synthetic transport error")
        status="completed"
        if isinstance(value,tuple): value,status=value
        for j in range(0,len(value),11):
            yield ev("delta.text_append",text=value[j:j+11])
        yield ev("delta.message_done",status=status)

class Reviewer:
    """Conduz os trechos do plugin a cada solicitacao, em vez de assumir duas tentativas."""
    def __enter__(self):
        self.p=subprocess.Popen(["node",str(HERE/"revisor.mts")],stdin=subprocess.PIPE,
                 stdout=subprocess.PIPE, encoding="utf-8",cwd=HERE)
        return self
    def step(self,**req):
        self.p.stdin.write(json.dumps(req)+"\n"); self.p.stdin.flush()
        line=self.p.stdout.readline()
        if not line: raise RuntimeError("O revisor Node parou.")
        return json.loads(line)
    def __exit__(self,*_):
        self.p.stdin.close()
        try: self.p.wait(timeout=5)
        except subprocess.TimeoutExpired: self.p.kill(); self.p.wait()
        self.p.stdout.close()

@contextlib.asynccontextmanager
async def start():
    m=Model()
    s.state.clear(); s.LIVE_TURNS.clear()
    metrics=ST/"metrics_history.jsonl"
    metrics.unlink(missing_ok=True)
    s.state.update(script=m,session="auto",api_key="somente-local",sessions={},
                   metrics_history=s._metrics.MetricsHistory(metrics))
    s.state["pool"]=s.ConnPool(ST/"nenhuma-conta.txt",max_conns=6)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=s.app),
            base_url="http://127.0.0.1",headers={"Authorization":"Bearer somente-local"},
            trust_env=False) as http:
        try: yield http,m
        finally:
            await asyncio.sleep(0)
            if s._BG_TASKS: await asyncio.gather(*list(s._BG_TASKS))
            await s.state["pool"].close_all()

async def request(http,body):
    r=await asyncio.wait_for(http.post("/v1/chat/completions",json=body),timeout=8)
    await asyncio.sleep(0)
    hist=s.state["metrics_history"]._mem
    metric={k:hist[-1].get(k) for k in ("ok","phase","chars","chunks")} if hist else {}
    if r.status_code!=200:
        return dict(http=r.status_code,text="",finish=None,tools=[],metric=metric)
    if body["stream"]:
        assert "text/event-stream" in r.headers["content-type"]
        frames=[line[6:] for line in r.text.splitlines() if line.startswith("data: ")]
        assert frames[-1]=="[DONE]"
        choices=[c for f in frames[:-1] for c in json.loads(f)["choices"]]
        value="".join((c["delta"].get("content") or "") for c in choices)
        calls=[tc for c in choices for tc in c["delta"].get("tool_calls",[])]
        finish=choices[-1]["finish_reason"]
    else:
        choice=r.json()["choices"][0]
        value=choice["message"].get("content") or ""
        calls=choice["message"].get("tool_calls",[])
        finish=choice["finish_reason"]
    for item in calls: item.pop("index",None)
    return dict(http=r.status_code,text=value,finish=finish,tools=calls,metric=metric)

def make(messages,stream):
    return dict(model="muse",messages=messages,tools=[TOOL],stream=stream)
async def main_steps(http,m,stream,answer="Conferi o teste. Resultado confirmado pelo arquivo de saída."):
    m.feed(RAW_TOOL)
    first=await request(http,make(PRE,stream))
    assert first["finish"]=="tool_calls" and len(first["tools"])==1
    tid=first["tools"][0]["id"]
    assert tid in s.state["pending_invokes"]
    history=PRE+[dict(role="assistant",content=None,tool_calls=first["tools"]),
                 dict(role="tool",tool_call_id=tid,content="PROVA_SOMA_4: teste 2 + 2 = 4 passou.")]
    m.feed(answer)
    post=await request(http,make(history,stream))
    assert m.continued==1 and post["text"]==answer and not s.state["pending_invokes"],post
    return history+[dict(role="assistant",content=post["text"])],post

async def one(http,m,reviewer,stream,scenario,answers,variant="base",shell=False,user=None,
              main_answer=None,long=False,compact=False,**kwargs):
    prior,post=await main_steps(http,m,stream,*([main_answer] if main_answer else []))
    if long: prior.insert(-1,dict(role="assistant",content="z"*510000))
    if compact:
        # A5: cliente compactou — tool calls/results e falas do
        # assistente saem do request; so user/system sobem. A evidencia
        # tem de voltar pelo LEDGER da conversa, nao pelo historico.
        prior=[mm for mm in prior if mm.get("role") in ("user","system")]
    start_at=len(m.calls); original=m.calls[0]["sid"]
    step=reviewer.step(begin=True,objective=OBJ,shell=shell,user=user)
    out=[]
    # Same pair for each review the plugin requests, independently of streaming.
    repeat_pair=scenario=="partial_changed"
    if not repeat_pair: m.feed(*answers)
    while step["type"]=="generate":
        if repeat_pair: m.feed(*answers)
        assert len(out)<2
        msg=prior+[dict(role="user",content=step["prompt"])]
        body=make(msg,stream)
        if variant in ("no_tools","isolated","schema"):
            body.pop("tools")
            body["tool_choice"]="none"
        if variant=="required":
            # G01 item 4: cliente EXIGE chamada num pedido de revisao —
            # o gateway normaliza para none (log ev=normalizado)
            body["tool_choice"]={"type":"function",
                                 "function":{"name":"read_demo"}}
        if variant=="json_object":
            body["response_format"]={"type":"json_object"}
        if variant in ("isolated","schema"):
            # Fixture sequential only. No toggling of production settings on the user's machine.
            body["user"]="review-demo-"+str(len(out))
        if variant in ("schema","schema_shared"): body["response_format"]=SCHEMA
        with patch.object(s,"AGENT_DISCIPLINE_ENABLED",variant not in ("isolated","schema")):
            r=await request(http,body)
        out.append(r)
        if r["http"]!=200:
            reviewer.step(abort=True)
            step=dict(type="result",action="http_error",attempts=len(out),reason="HTTP "+str(r["http"]))
            break
        step=reviewer.step(text=r["text"])
    if kwargs.get("post_execute"):
        # G10 (12.2): apos a revisao, um turno NORMAL do executor na
        # mesma conversa — a geracao executa, entrega texto e as tools
        # seguem registradas na conexao (revisao nao desregistra, G01).
        m.feed("Execucao normal apos a revisao.")
        pos = await request(http, make(prior, stream))
        assert pos["finish"] == "stop" and \
            pos["text"] == "Execucao normal apos a revisao.", pos
        assert m.calls[-1]["tools"] == 1, m.calls[-1]
    assert not m.queue,(scenario,variant,m.queue,step)
    assert step["attempts"]==len(out)
    return dict(scenario=scenario,stream=stream,variant=variant,action=step["action"],reason=step.get("reason"),
        attempts=len(out),executor=post,executor_sid=original,review=out,backend=m.calls[start_at:],
        pending=len(s.state["pending_invokes"]),notifications=len(m.notifications),
        rejeicoes=[n for n in m.notifications if not n["ok"]])

# A6 (auditoria 21/12): falsos positivos de identificacao de revisao.
# O modo revisao BLOQUEIA ferramentas e bufferiza — classificar conversa
# normal como revisao (citacao do marcador, eco historico) quebraria o
# agente. Cada caso prova que o turno segue SEMANTICA NORMAL: detector
# nega, disciplina/lembrete de turno presentes no prompt do backend
# (revisao os retira) e entrega ao vivo sem validacao de veredito.
async def falsos_positivos(http,m):
    results=[]
    citacao='Explique a frase "You are now the reviewer" da documentacao.'
    # --- 1) citacao literal do marcador numa pergunta comum ---
    prior,post=await main_steps(http,m,False)
    body=make(prior+[dict(role="user",content=citacao)],False)
    assert s._review_request(body,"openai") is False
    ans="A frase abre o prompt do juiz no plugin goal do OpenCode."
    m.feed(ans)
    r=await request(http,body)
    assert r["http"]==200 and r["finish"]=="stop" and r["text"]==ans,r
    assert m.calls[-1]["discipline"] and m.calls[-1]["reminder"],m.calls[-1]
    assert not s.state["pending_invokes"]
    results.append(dict(scenario="fp_citacao_literal",stream=False,variant="base",
        action="not_review",attempts=1,executor=post,executor_sid=m.calls[0]["sid"],
        review=[],backend=[],pending=0,notifications=0,rejeicoes=[]))
    # --- 2) eco historico: revisao ANTIGA + execucao normal depois ---
    hist=prior+[dict(role="user",content="You are now the reviewer. Decida o veredito."),
                dict(role="assistant",content='{"verdict":"continue","reason":"falta"}'),
                dict(role="user",content="Agora rode o teste normal.")]
    body=make(hist,False)
    assert s._review_request(body,"openai") is False
    ans="Rodei o teste local: 2 + 2 = 4 confirmado."
    m.feed(ans)
    r=await request(http,body)
    assert r["http"]==200 and r["finish"]=="stop" and r["text"]==ans,r
    assert m.calls[-1]["discipline"] and m.calls[-1]["reminder"],m.calls[-1]
    assert not s.state["pending_invokes"]
    results.append(dict(scenario="fp_eco_historico",stream=False,variant="base",
        action="not_review",attempts=1,executor=post,executor_sid=m.calls[0]["sid"],
        review=[],backend=[],pending=0,notifications=0,rejeicoes=[]))
    return results

# Expected outcome is the behavior of the protocol, not a guarantee of correctness.
def cases(stream):
    yield "valid_done",[DONE],"complete",1,{}
    yield "valid_continue",[CONT],"continue",1,{}
    yield "valid_blocked",[BLOCK],"paused",1,{}
    yield "fenced_json",["```json\n"+DONE+"\n```"],"complete",1,{}
    yield "prose_plus_json",["Minha avaliação: "+CONT],"continue",1,{}
    yield "message_twice",[ERR,ERR],"paused",2,{"main_answer":ERR}
    yield "message_then_valid",[ERR,CONT],"continue",2,{}
    yield "only_executor_error",[CONT],"continue",1,{"main_answer":ERR}
    yield "only_review_error",[ERR,ERR],"paused",2,{}
    yield "valid_52",[VALID52],"continue",1,{}
    yield "error_then_valid_52",[ERR,VALID52],"continue",2,{}
    yield "review_failed_status",[(ERR,"failed")]*2,"paused",2,{}
    yield "review_cancelled_status",[(ERR,"cancelled")]*2,"paused",2,{}
    yield "interrupted_message_recovered",[(ERR,"interrupted"),CONT],"continue",1,{}
    # Each reviewer request receives the same interrupted text, then a valid recovery.
    # A second pair is consumed only if the first response is not usable.
    cut=[(BROKEN,"interrupted"),CONT]
    yield "partial_changed",cut,"continue",1,{}
    yield "partial_aligned",[(ALIGNED,"interrupted"),CONT],"continue",1,{}
    yield "partial_schema_shared",cut,"continue",1,{"variant":"schema_shared"}
    yield "partial_isolated",cut,"continue",2,{"variant":"isolated"}
    yield "partial_schema_isolated",cut,"continue",1,{"variant":"schema"}
    yield "same_length_other_text",[TWIN,TWIN],"paused",2,{}
    yield "two_plain_answers",["O teste passou.","Tudo certo."],"paused",2,{}
    yield "two_missing_reasons",['{"verdict":"done"}']*2,"paused",2,{}
    # G02: objetos CONTRADITORIOS sao ambiguous — o texto original segue
    # ao juiz (o parser de referencia le do 1o { ao ultimo } e falharia
    # no span multiplo); o juiz usa a propria tentativa 2 e o objeto
    # unico limpo segue. Equivalentes (mesmo verdict/reason/next_step)
    # continuam sendo normalizados.
    yield "two_objects",[(DONE+"\n"+CONT),CONT],"continue",2,{}
    yield "invalid_enum",['{"verdict":"yes","reason":"ok"}']*2,"paused",2,{}
    yield "wait_without_shell",[WAIT,WAIT],"paused",2,{}
    yield "wait_with_shell",[WAIT],"wait",1,{"shell":True}
    yield "paused_no_user",[PAUSED,PAUSED],"paused",2,{}
    yield "paused_by_user",[PAUSED],"paused",1,{"user":"Pause o objetivo."}
    yield "tool_instead_of_verdict",[RAW_TOOL,RAW_TOOL],"paused",2,{}
    yield "tool_then_valid",[RAW_TOOL,CONT],"continue",2,{}
    # G01 (12.2): invoke emitido PELO NUDGE em revisao tambem e
    # bloqueado e rejeitado ao backend (o buraco do nudge da rodada
    # nova). Cada request tem o orcamento proprio de 2 (G05): o juiz
    # faz 2 tentativas => 4 geracoes, e so a geracao 2 (nudge da 1a
    # tentativa) emite invoke => 1 rejeicao.
    yield "tool_in_nudge",[(BROKEN,"interrupted"),RAW_TOOL,
                           (BROKEN,"interrupted"),
                           (BROKEN,"interrupted")],"paused",2,{}
    # G01 item 4 (12.2): tool_choice required no pedido de revisao e
    # normalizado para none — sem TOOL_NUDGE/force_call, o veredito
    # valido segue de primeira (pre-fix: REQUIRED_FAIL_WARNING).
    yield "review_tool_choice_required",[CONT],"continue",1,{"variant":"required"}
    # 12.2: response_format json_object com revisao — o modo JSON
    # valida o agregado e a camada de contrato da revisao fica
    # idempotente por cima.
    yield "review_json_object",[CONT],"continue",1,{"variant":"json_object"}
    # 12.2: revisao seguida de execucao normal na mesma conversa —
    # capabilities do executor intactas (G01 nao desregistra).
    yield "review_then_execute",[CONT],"continue",1,{"post_execute":True}
    yield "transport_error",["<transport-error>"],"http_error",1,{}
    yield "empty_retry",["",CONT],"continue",1,{}
    # G05: nudge consome o orcamento UNICO por request (1 inicial + 1
    # recuperacao) — o 2o nudge do MESMO request e suprimido SEM nova
    # geracao. Sem o teto, o 5o turno levantaria "geracao adicional sem
    # resposta programada" e o cenario falharia por si so.
    yield "budget_nudge_cap",[(BROKEN,"interrupted")]*4,"paused",2,{}
    # G06 (so stream: o teto atua no modo bufferizado): buffer curto
    # trunca o veredito — texto cortado NUNCA vale veredito (G06); o
    # juiz falha as duas proprias tentativas e pausa. O turn-policy
    # ACEITA o texto truncado de 48 chars como entregavel (status
    # completed) — sem nudge: 1 geracao por tentativa do juiz.
    # A1 (auditoria 21/12): o corte cai DENTRO do objeto (fragmento
    # quebrado nunca parseou) — a entrega agora e a NOTA fixa sem JSON,
    # nunca o prefixo.
    if stream:
        yield "overflow_truncated",[DONE]*2,"paused",2,{"variant":"overflow"}
        # A1 (auditoria 21/12): teto que corta DEPOIS de um objeto
        # completo ("done" integro + correcao "continue" fora do teto).
        # Pre-fix o gateway entregava o prefixo e o parser do revisor
        # (1o { ate ultimo }) aceitava o "done" e CONCLUIA o goal em 1
        # tentativa. Pos-fix a entrega e a nota sem JSON — as duas
        # tentativas do juiz falham e o goal pausa (fail-closed).
        yield "overflow_after_complete",[DONE_TAIL]*2,"paused",2,{"variant":"overflow_complete"}
    # A5/G07 (auditoria 21/12): revisao com historico COMPACTADO pelo
    # cliente (tool calls/results fora do request) — o ledger de
    # evidencias da conversa re-envia PROVA_SOMA_4 ao prompt do juiz;
    # a decisao depende de evidencia observavel mesmo sem o historico.
    yield "evidence_after_compaction",[CONT],"continue",1,{"compact":True}
    yield "long_context_valid",[CONT],"continue",1,{"long":True}
    yield "long_context_invalid",[ERR,ERR],"paused",2,{"long":True}
    yield "omit_tools_same_connection",[ERR,ERR],"paused",2,{"variant":"no_tools"}
    yield "isolated_valid",[CONT],"continue",1,{"variant":"isolated"}
    yield "isolated_error",[ERR,ERR],"paused",2,{"variant":"isolated"}
    yield "isolated_second_ok",[ERR,CONT],"continue",2,{"variant":"isolated"}
    yield "schema_second_ok",[ERR,CONT],"continue",1,{"variant":"schema"}
    yield "schema_persistent",[ERR]*4,"paused",2,{"variant":"schema"}
    yield "schema_shared_second_ok",[ERR,CONT],"continue",1,{"variant":"schema_shared"}
    yield "schema_two_broken",['{"verdict":"done"}']*4,"paused",2,{"variant":"schema"}

async def suite():
    sys.addaudithook(no_network)
    results=[]; failures=[]
    with patch.object(s,"MuseClient",FakeClient),Reviewer() as rev:
        for stream in (False,True):
            for name,answers,expected,count,kwargs in cases(stream):
                log=io.StringIO()
                try:
                    with contextlib.redirect_stdout(log):
                        async with start() as (http,m):
                            # G10/G06: as variantes overflow encurtam o
                            # teto do buffer SOMENTE nestes cenarios
                            # (with garante o restore mesmo com
                            # divergencia).
                            if kwargs.get("variant")=="overflow":
                                cap=patch.object(s,"_JSON_BUFFER_MAX_CHARS",48)
                            elif kwargs.get("variant")=="overflow_complete":
                                # A1: corta DEPOIS do objeto completo
                                cap=patch.object(s,"_JSON_BUFFER_MAX_CHARS",CAP_COMPLETE)
                            else:
                                cap=contextlib.nullcontext()
                            with cap:
                                r=await one(http,m,rev,stream,name,answers,**kwargs)
                            assert (r["action"],r["attempts"])==(expected,count),r
                            rx=r["review"]; gen=r["backend"]
                            if expected=="paused" and count==2: assert r["reason"]==PAUSE
                            if expected=="paused" and count==1: assert r["reason"]!=PAUSE
                            if name=="transport_error": assert rx[0]["http"]==502
                            if name=="message_twice":
                                for v in [r["executor"],*rx]:
                                    assert v["http"]==200 and v["finish"]=="stop"
                                    assert v["text"]==ERR and v["metric"]["ok"] is True and v["metric"]["chars"]==52
                                    assert v["metric"]["phase"]=="completed"
                            if name in ("valid_52","error_then_valid_52"):
                                assert rx[-1]["text"]==VALID52
                                for v in rx:
                                    assert v["metric"]==dict(ok=True,phase="completed",chars=52,chunks=5)
                                    assert v["http"]==200 and v["finish"]=="stop"
                            if name in ("review_failed_status","review_cancelled_status"):
                                for v in rx:
                                    assert v["text"]==ERR and v["metric"]["ok"] is True
                                    assert v["http"]==200 and v["finish"]=="stop"
                                    assert v["metric"]["phase"]==name.split("_")[1]
                            if name in ("partial_changed","interrupted_message_recovered"):
                                # GOAL-REVIEW: review_buffer entrega o
                                # objeto unico recuperado nos dois modos
                                # (pre-fix stream concatenava o fragmento)
                                assert len(gen)==2*len(rx)
                                assert all(x["text"]==CONT for x in rx)
                                assert all(x["metric"]["phase"]=="completed" and x["metric"]["ok"] is True for x in rx)
                            if name in ("partial_aligned","partial_schema_shared","partial_schema_isolated"):
                                assert rx[0]["text"]==CONT and len(gen)==2
                            if name=="partial_isolated":
                                assert rx[0]["text"]==BROKEN and rx[1]["text"]==CONT and len(gen)==2
                            if name=="valid_continue": assert rx[0]["text"]==CONT
                            if name=="two_objects":
                                # G02: eval 1 entrega o texto ORIGINAL
                                # (ambiguous), juiz falha o parse e usa
                                # a tentativa 2; eval 2 entrega o objeto
                                # unico limpo
                                assert rx[0]["text"]==DONE+"\n"+CONT \
                                    and rx[1]["text"]==CONT and len(gen)==2
                            if name.startswith("tool_"):
                                # GOAL-REVIEW v2: invoke no pedido de
                                # revisao e bloqueado — o cliente NUNCA ve
                                # tools (o texto segue quando a geracao o
                                # produziu: tool_in_nudge entrega o
                                # fragmento interrompido do turno principal)
                                assert not rx[0]["tools"] and \
                                    not any(v["tools"] for v in rx)
                                # G10 regra 4: a rejeicao chega AO BACKEND em
                                # toda geracao que emitiu invoke — ok=False +
                                # code=review_forbidden (nao basta ausencia de
                                # tools na resposta ao cliente)
                                tools_gen=[g for g in gen if g["event"]=="tool"]
                                assert tools_gen, (name,gen)
                                assert len(r["rejeicoes"])==len(tools_gen), \
                                    (name,len(r["rejeicoes"]),len(tools_gen))
                                assert all(not n["ok"] and n["error"]
                                           and n["error"]["code"]=="review_forbidden"
                                           for n in r["rejeicoes"]), r["rejeicoes"]
                            if name in ("tool_instead_of_verdict",
                                        "tool_then_valid"):
                                # geracao PURAMENTE invoke (o invoke veio no
                                # turno principal): nada de texto ao cliente
                                assert not rx[0]["text"]
                            if name=="budget_nudge_cap":
                                # G05: exatamente 2 geracoes por request
                                # (inicial + 1 recuperacao); o 2o nudge e
                                # suprimido — e todas as geracoes chegaram
                                # como turno interrompido
                                assert len(gen)==4, len(gen)
                                assert all(g["event"]=="interrupted" for g in gen)
                            if name=="overflow_truncated":
                                # G06/A1: entregue e a NOTA fixa sem
                                # JSON — nunca o prefixo truncado (nem
                                # fabricado, nem "aceitavel pelo
                                # parser"); as 2 tentativas do juiz
                                # falham sobre texto identico
                                # (1 geracao por tentativa)
                                assert len(gen)==2, len(gen)
                                assert all(v["text"]==s._REVIEW_OVERFLOW_NOTE
                                           for v in rx), rx
                            if name=="overflow_after_complete":
                                # A1 (auditoria): prefixo continha o
                                # "done" COMPLETO (o furo real: parser
                                # do revisor aceitava e concluida o
                                # goal em 1 tentativa). Pos-fix: nota
                                # sem JSON nas duas tentativas -> paused
                                assert len(gen)==2, len(gen)
                                assert all(v["text"]==s._REVIEW_OVERFLOW_NOTE
                                           for v in rx), rx
                                assert not any("verdict" in v["text"]
                                               for v in rx), rx
                            if name=="tool_in_nudge":
                                # G01: a rejeicao parte do NUDGE (gen 1 e o
                                # turno interrompido; gen 2 emite invoke) e
                                # o orcamento por request (G05) limita a 2
                                # geracoes por tentativa do juiz (4 no
                                # total); so o nudge da 1a tentativa emitiu
                                # invoke => 1 rejeicao review_forbidden
                                assert len(gen)==4, len(gen)
                                assert gen[1]["event"]=="tool", gen[1]
                                assert len(r["rejeicoes"])==1 and \
                                    r["rejeicoes"][0]["error"]["code"]=="review_forbidden", \
                                    r["rejeicoes"]
                            if name=="review_tool_choice_required":
                                # G01 item 4: sem TOOL_NUDGE (1 geracao) e
                                # o veredito limpo segue de primeira
                                assert len(gen)==1 and \
                                    rx[0]["text"]==CONT, (len(gen),rx)
                            if name=="review_json_object":
                                assert len(gen)==1 and \
                                    rx[0]["text"]==CONT, (len(gen),rx)
                            if name=="schema_second_ok": assert rx[0]["text"]==CONT and len(gen)==2
                            if name=="schema_persistent": assert len(gen)==4
                            if name=="long_context_valid":
                                # A5 (auditoria): o teto do flatten
                                # derruba o tool result antigo (z*510000
                                # come o orcamento) — a evidencia tem de
                                # chegar MESMO ASSIM, pelo ledger da
                                # conversa; o juiz decide sobre
                                # evidencia observavel, nao sobre fé
                                assert gen[0]["review"] and \
                                    gen[0]["evidence"], gen[0]
                            if name=="evidence_after_compaction":
                                # A5: historico compactado SEM o tool
                                # result (o flatten nao renderiza
                                # "[tool result") — PROVA_SOMA_4 volta
                                # pelo ledger ("evidence ledger" no
                                # prompt), nao pelo historico
                                assert gen[0]["review"], gen[0]
                                assert gen[0]["evidence"] and \
                                    gen[0]["ledger"], gen[0]
                            if r["variant"] in ("isolated","schema"):
                                assert all(v["sid"]!=r["executor_sid"] and not v["discipline"] and not v["reminder"]
                                           and v["tools"]==0 for v in gen)
                            else:
                                # GOAL-REVIEW v3 (G07): o juiz NAO recebe a
                                # disciplina de execucao nem o lembrete de
                                # turno (instrucoes de AGIR) — base e
                                # isolada agora coincidem nesse ponto; a
                                # sessao segue COMPARTILHADA na base (mesmo
                                # sid) e a conexao quente mantem as
                                # capabilities do executor (tools==1 —
                                # revisao nao desregistra para nao quebrar
                                # turno concorrente; invoke e bloqueado
                                # por swallow+rejeicao).
                                assert gen[0]["sid"]==r["executor_sid"] \
                                    and not gen[0]["discipline"] \
                                    and not gen[0]["reminder"] \
                                    and gen[0]["tools"]==1
                            assert not any(en.in_flight for en in s.state["pool"].entries.values())
                            # G10 regra 3: pendencias VAZIAS inclusive nos
                            # casos tool_* — invoke bloqueado nao registra
                            # pendencia executavel (G01)
                            assert not r["pending"]
                            results.append(r)
                except Exception as e:
                    print("FAIL",name,stream,str(e)[:440],file=sys.stderr)
                    print(log.getvalue()[-390:],file=sys.stderr)
                    failures.append((name,stream,str(e)[:390]))
        # A6: falsos positivos do detector de revisao (citacao literal,
        # eco historico + execucao normal) — turnos que DEVEM seguir
        # semantica normal de execucao.
        with contextlib.redirect_stdout(io.StringIO()):
            async with start() as (http,m):
                results.extend(await falsos_positivos(http,m))
    return results,failures

if __name__=="__main__":
    try:
        results,failures=asyncio.run(suite())
        out=Path.cwd()/"execucoes.json"
        data={"server_sha256_lf":SRC_HASH,"node":subprocess.check_output(["node","--version"],text=True).strip(),
              "python":sys.version.split()[0],"cases":results,"failures":failures}
        if out.exists(): out=Path.cwd()/("execucoes-"+os.urandom(4).hex()+".json")
        with out.open("x",encoding="utf-8") as fp:
            json.dump(data,fp,indent=2,ensure_ascii=False)
        print(f"{len(results)} verificacoes confirmadas, {len(failures)} divergencias. {out.name}")
        if failures: raise SystemExit(1)
    finally:
        TEMP.cleanup()
