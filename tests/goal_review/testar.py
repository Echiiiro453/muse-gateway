"""Teste local do /goal sobre o Muse Gateway (vendido de muse-testes-goal).

Origem: pacote muse-testes-goal (21/12) que reproduziu o aviso
"The goal reviewer gave no usable verdict" do plugin goal do OpenCode
v2.6.6 contra o gateway 26c066b. Vendido como regressao de CI com as
expectativas atualizadas para o POS-FIX (GOAL-REVIEW: review_buffer):
partial_changed com stream agora CONTINUA de primeira (antes pausava
apos 2 avaliacoes) e o texto entregue ao revisor e sempre o objeto
unico recuperado, sem o fragmento interrompido concatenado.
POS-FIX v2 (21/12, endurecimento): o veredito bufferizado sai VALIDADO
como objeto unico (two_objects agora continua de primeira com o ultimo
objeto) e invokes emitidos no pedido de revisao sao BLOQUEADOS (o juiz
nao executa ferramentas; a avaliacao termina em 1 geracao).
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
        self.m.notifications.append(inv_id)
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
            evidence="PROVA_SOMA_4" in prompt,prompt_chars=len(prompt)))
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
              main_answer=None,long=False):
    prior,post=await main_steps(http,m,stream,*([main_answer] if main_answer else []))
    if long: prior.insert(-1,dict(role="assistant",content="z"*510000))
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
    assert not m.queue,(scenario,variant,m.queue,step)
    assert step["attempts"]==len(out)
    return dict(scenario=scenario,stream=stream,variant=variant,action=step["action"],reason=step.get("reason"),
        attempts=len(out),executor=post,executor_sid=original,review=out,backend=m.calls[start_at:],
        pending=len(s.state["pending_invokes"]),notifications=len(m.notifications))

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
    yield "two_objects",[(DONE+"\n"+CONT)],"continue",1,{}
    yield "invalid_enum",['{"verdict":"yes","reason":"ok"}']*2,"paused",2,{}
    yield "wait_without_shell",[WAIT,WAIT],"paused",2,{}
    yield "wait_with_shell",[WAIT],"wait",1,{"shell":True}
    yield "paused_no_user",[PAUSED,PAUSED],"paused",2,{}
    yield "paused_by_user",[PAUSED],"paused",1,{"user":"Pause o objetivo."}
    yield "tool_instead_of_verdict",[RAW_TOOL,RAW_TOOL],"paused",2,{}
    yield "tool_then_valid",[RAW_TOOL,CONT],"continue",2,{}
    yield "transport_error",["<transport-error>"],"http_error",1,{}
    yield "empty_retry",["",CONT],"continue",1,{}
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
                            if name=="two_objects": assert rx[0]["text"]==CONT and len(gen)==1
                            if name.startswith("tool_"):
                                # GOAL-REVIEW v2: invoke no pedido de revisao
                                # e bloqueado - cliente nao ve tools nem texto
                                assert not rx[0]["tools"] and not rx[0]["text"]
                            if name=="schema_second_ok": assert rx[0]["text"]==CONT and len(gen)==2
                            if name=="schema_persistent": assert len(gen)==4
                            if name=="long_context_valid": assert gen[0]["review"] and not gen[0]["evidence"]
                            if r["variant"] in ("isolated","schema"):
                                assert all(v["sid"]!=r["executor_sid"] and not v["discipline"] and not v["reminder"]
                                           and v["tools"]==0 for v in gen)
                            else:
                                assert gen[0]["sid"]==r["executor_sid"] and gen[0]["discipline"] and gen[0]["tools"]==1
                            assert not any(en.in_flight for en in s.state["pool"].entries.values())
                            if not name.startswith("tool_"): assert not r["pending"]
                            results.append(r)
                except Exception as e:
                    print("FAIL",name,stream,str(e)[:440],file=sys.stderr)
                    print(log.getvalue()[-390:],file=sys.stderr)
                    failures.append((name,stream,str(e)[:390]))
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
