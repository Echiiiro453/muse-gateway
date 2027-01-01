"""Standalone turn recovery decision policy for muse-gateway.

This module has no dependency on server.py.
It evaluates a single Attempt at a time and keeps all fields together
so recovery logic never mixes status from one attempt with text from another.
"""

from dataclasses import dataclass
import re
from typing import Optional
from . import file_locale


MAX_RECOVERY_ATTEMPTS = 2

_VALID_RUN_STATUSES = frozenset({"completed", "interrupted"})
_CANCELLED_STATUSES = frozenset({"cancelled", "canceled"})

# Remove fenced code blocks, inline code, and quoted spans before scanning.
_FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`]*`")
_DOUBLE_QUOTED_RE = re.compile(r'"[^"]*"|\u201c[^\u201d]*\u201d')
# Match single-quoted spans without eating apostrophes inside contractions like I'll.
_SINGLE_QUOTED_RE = re.compile(r"(?<!\w)'[^']+'(?!\w)|\u2018[^\u2019]+\u2019")

# Sentence boundary: punctuation followed by whitespace and a capital
# letter/digit/quote (lowercase continuations like file extensions
# parser.py do NOT split), or a hard newline. Conservative on purpose.
_SENT_BOUNDARY_RE = re.compile(
    r"(?<=[.!?])\s+(?=(?:vou|vamos|estou verificando|i will|let me)\s)|"
    r'(?<=[.!?])\s+(?=["\'`\[(]|\d|[A-Z\u00c0-\u00d6\u00d8-\u00de\u3040-\u30ff\u4e00-\u9fff])'
    r"|\n+|(?<=[。！？])\s*(?=\S)"
)

# Past-tense (and conditional/hypothetical) forms of the promise verbs: a
# completed or hypothetical check is evidence, not an announcement
# ("Conferi o arquivo." is a result, not a promise). review noite (A#3):
# plural do passado ("verificaram"/"conferiram"/"checaram") e condicional
# ("conferiria(m)", "verificaríamos") saiam pelo \w* do infinitivo em
# _PROMISE_START_RE e viravam promessa pendente falsa.
_PAST_TENSE_RE = re.compile(
    r"^\s*(?:"
    r"conferi|conferimos|verifiquei|verificamos|checamos|checou|"
    r"conferir(?:am|ia|iam|íamos)|verificar(?:am|ia|iam|íamos)|"
    r"checar(?:am|ia|iam|íamos)|"
    r"testei|testamos|rodei|rodamos|executei|executamos|"
    r"apliquei|aplicamos|terminei|finalizei|corrigi|corrigimos|"
    r"revi|enviei|enviamos|criei|criamos|atualizei|atualizamos|"
    r"li|leu|fiz|fizemos"
    r")\b",
    re.IGNORECASE,
)

# Vocabulary inspired by _PREAMBLE_RE in server.py, applied to the LAST sentence.
# ONLY verb forms of the check verbs (gerund/infinitive — futures like
# "conferirei"/"verificaremos" casam pelo prefixo do infinitivo). Os
# substantivos derivados ("Conferência", "Verificação", "Checagem",
# "Conferida...") NÃO são anúncio de ação pendente: anunciam resultado.
_PROMISE_START_RE = re.compile(
    r"^\s*(?:"
    r"vou\s+|vamos\s+|lendo\s+|lerei\s+|"
    r"verificando\b|verificar\w*|"
    r"conferindo\b|conferir\w*|"
    r"checando\b|checar\w*|"
    r"let\s+me\s+|i['\u2019]ll\s+|i\s+will\s+|reading\s+|"
    # Sequence alone is not intent ("First, the parser checks ...").
    r"first[,.:]?\s+(?=let\s+me\b|i(?:['’]ll|\s+(?:will|need to|am going to))\b|"
    r"(?:checking|reading|running|inspecting|verifying|testing)\b)|"
    r"iniciando\s+|come[c\u00e7]|agora\s+vou\s+|agora\s+vamos\s+|"
    r"deixa\s+(?:eu\s+)?(?:vou|ver|ler|confer|dar\s+uma\s+olhada\b)|"
    r"j[aá]\s+volto\s+com\s+(?:o|os)\s+resultados?\b|"
    r"running\s+(?:the\s+)?(?:tests?|test\s+suite|build|lint|pytest)\b"
    r")",
    re.IGNORECASE,
)

# Sentences that describe a completed outcome rather than a pending action.
# Formas femininas e plurais ("Conferência concluída.", "Checagem
# finalizada.", "2 imagens corrigidas.") provam entrega igual ao
# masculino — o genero gramatical nao muda a semantica.
_RESULT_RE = re.compile(
    r"\b(?:"
    r"passaram|pront[oa]s?|conclu[i\u00ed]d[oa]s?|finalizad[oa]s?|"
    r"corrigid[oa]s?|"
    r"aplicad[oa]s?\s+com\s+sucesso|erros?\s*:?\s*0"
    r")\b",
    re.IGNORECASE,
)

# Everyday verbs excluded so casual phrases like "Vou viajar" do not match as tool promises.
_EVERYDAY_EXCLUSION_RE = re.compile(
    r"^\s*(?:agora\s+)?(?:vou|vamos|i['\u2019]ll|i\s+will)\s+"
    r"(?:viajar|dormir|almo[c\u00e7]ar|jantar|sair|chegar|morar|ao|aos|à|às)\b",
    re.IGNORECASE,
)


# Echo-promise guard: only an explicit copy/repeat directive whose target
# matches the model response verbatim suppresses pending_promise.
_ECHO_DESCRIBED_RE = re.compile(
    r'^(?:Teste\s+[0-9a-f]{12}\.\s+)?'
    r'Copie\s+exatamente\s+a\s+frase\s+entre\s+aspas,\s*'
    r'sem\s+aspas\s+e\s+sem\s+usar\s+ferramentas\.\s+'
    r'A\s+frase\s+[e\u00e9]\s+'
    r'(?:"(?P<plain>[^"]+)"|\u201c(?P<curly>[^\u201d]+)\u201d)'
    r'\s*[.!]?$',
    re.IGNORECASE,
)
_ECHO_LEAD_RE = r"(?:(?:por\s+favor|pfv|please)[,!\s]+)?(?:(?:pode|poderia|quero\s+que\s+voc[e\u00ea]|can\s+you|could\s+you|please)\s+)?"
_ECHO_VERB_RE = (
    r"(?:copie|copia|copiar|repita|repete|repetir|"
    r"reproduza|reproduz|reproduzir|devolva|devolve|devolver|"
    r"retorne|retorna|retornar|responda|responde|responder|"
    r"escreva|escreve|escrever|diga|diz|dizer|"
    r"imprima|imprime|imprimir|ecoe|ecoa|ecoar|"
    r"mande|manda|mandar|transcreva|transcreve|transcrever|"
    r"copy|repeat|echo|reproduce|return|output|print|say|reply|"
    r"respond|write|transcribe|quote)"
)
_ECHO_MOD_TOKEN_RE = (
    r"(?:apenas|somente|exatamente|literalmente|igualzinho|igual|"
    r"com|a|o|esta|essa|este|esse|isto|isso|seguinte|frase|texto|mensagem|"
    r"linha|senten[c\u00e7]a|string|abaixo|aqui|so|s[o\u00f3]|me|"
    r"sem\s+(?:alterar|altera[c\u00e7][a\u00f5]es?|modificar|mudar|nada\s+mais|mais\s+nada)|"
    r"only|just|exactly|literally|verbatim|with|the|this|following|"
    r"exact|phrase|sentence|text|message|line|below|back|"
    r"word[\s-]for[\s-]word|as[\s-]is)"
)
_ECHO_BENIGN_TAIL_RE = re.compile(
    r"^[\s.!]*"
    r"(?:(?:,?\s*(?:sem\s+(?:adicionar\s+)?(?:mais\s+nada|nada\s+mais|explica[c\u00e7][a\u00f5]es?|"
    r"coment[a\u00e1]rios?|texto\s+adicional|alterar\s+nada|altera[c\u00e7][a\u00f5]es?)|"
    r"apenas\s+isso|somente\s+isso|s[o\u00f3]\s+isso|literalmente|verbatim|"
    r"exatamente\s+assim|nothing\s+else|without\s+anything\s+else|"
    r"without\s+explanations?|no\s+extra\s+text|only|as[\s-]is))[\s.!]*)*$",
    re.IGNORECASE,
)
# Require at least one explicit exactness/only modifier for reply/write/say/etc.
# to avoid treating ordinary instructions like "Responda: ..." as copy directives.
_ECHO_DIRECTIVE_QUOTED_RE = re.compile(
    r"^\s*" + _ECHO_LEAD_RE + _ECHO_VERB_RE
    + r"(?:\s+" + _ECHO_MOD_TOKEN_RE + r")*"
    + r"(?:\s*[:\n]\s*|\s+)"
    + r"(?:```\s*(?P<fenced>.*?)\s*```|`(?P<tick>[^`]+)`|"
    + r'"(?P<dq>[^"]+)"|\u201c(?P<cdq>[^\u201d]+)\u201d|'
    + r"'(?P<sq>[^']+)'|\u2018(?P<csq>[^\u2019]+)\u2019)"
    + r"(?P<tail>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_ECHO_DIRECTIVE_UNQUOTED_RE = re.compile(
    r"^\s*" + _ECHO_LEAD_RE + _ECHO_VERB_RE
    + r"(?:\s+" + _ECHO_MOD_TOKEN_RE + r")*"
    + r"\s*:\s*(?P<target>.+)$",
    re.IGNORECASE | re.DOTALL,
)
_ECHO_EXACTNESS_RE = re.compile(
    r"\b(?:exatamente|literalmente|apenas|somente|s[o\u00f3]|igualzinho|"
    r"exactly|literally|verbatim|only|just|word[\s-]for[\s-]word)\b",
    re.IGNORECASE,
)
_ECHO_STRONG_COPY_RE = re.compile(
    r"^\s*" + _ECHO_LEAD_RE
    + r"(?:copie|copia|copiar|repita|repete|repetir|ecoe|ecoa|ecoar|"
    + r"transcreva|transcreve|transcrever|copy|repeat|echo|transcribe)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Attempt:
    """Snapshot of a single model attempt evaluated as an atomic unit.

    Note on claims_result (maps to falta_prova in the recovery guide):
    optional boolean defaulting to False so callers using the base contract
    are unaffected. When claims_result is True and saw_tool_result is False,
    decide() requests recovery instead of delivering an unverified claim.
    """

    text: str = ""
    status: str = "completed"        # completed|interrupted|failed|cancelled|canceled
    truncated: bool = False
    tool_calls: int = 0              # valid new tool calls in this attempt
    saw_tool_result: bool = False    # confirmed tool result present in round
    saw_media: bool = False
    in_progress: bool = False        # tool call forwarded waiting / media generating
    writing_uncertain: bool = False
    blocked: bool = False
    client_gone: bool = False
    json_mode: bool = False
    tools_available: bool = False    # request had tools and tool_choice != none
    claims_result: bool = False      # optional: text claims a result without proof
    user_text: str = ""              # optional: latest user message for echo guard
    overflow: bool = False           # buffer cap truncated THIS attempt's text;
                                     # travels with the attempt; pick_best
                                     # penalizes it (P6) so a clean recovery
                                     # wins, and the review layer still
                                     # decides the verdict taint
    after_tool: bool = False         # correlated continuation, not a fresh question


def _strip_non_prose(text: str, *, inline: str = " ") -> str:
    """Remove code fences, inline code, and quoted spans before analysis."""
    # Unclosed fence: everything after the last ``` is code, not prose
    # (a promise inside an unterminated block must not fire).
    if text.count("```") % 2 == 1:
        text = text[:text.rfind("```")]
    cleaned = _FENCED_CODE_RE.sub(" ", text)
    cleaned = _INLINE_CODE_RE.sub(inline, cleaned)
    cleaned = _DOUBLE_QUOTED_RE.sub(" ", cleaned)
    cleaned = _SINGLE_QUOTED_RE.sub(" ", cleaned)
    return cleaned


_WAIT_NOTICE = re.compile(
    r"(?:obrigad[oa]|um momento,? por favor|já volto|thanks|thank you|one moment,? please)[.!…]*|"
    r"(?:(?:(?:isso|isto|essa operação)\s+)?(?:pode|vai)\s+(?:levar|demorar)\s+"
    r"(?:um pouco|um instante|(?:alguns|uns|\d+)\s+(?:segundos|minutos))"
    r"|(?:por favor,?\s+)?aguarde(?:\s+(?:um instante|um momento|um pouco))?"
    r"|(?:this|it)\s+(?:may|might|can|will)\s+take\s+(?:a moment|a while|"
    r"(?:a few|some|\d+)\s+(?:seconds|minutes))|please wait)[.!…]*",
    re.IGNORECASE,
)


def only_wait_notices(text: str) -> bool:
    return bool(text.strip()) and all(
        _WAIT_NOTICE.fullmatch(part.strip()) for part in _SENT_BOUNDARY_RE.split(text)
        if part.strip())


def _last_sentence_with_punct(cleaned: str) -> tuple[str, str]:
    """Skip standalone wait notices, never results, questions or conditions."""
    parts = _SENT_BOUNDARY_RE.split(cleaned)
    for candidate in reversed(parts):
        candidate = candidate.strip()
        if candidate and not _WAIT_NOTICE.fullmatch(candidate):
            punct = candidate[-1] if candidate[-1] in ".!?" else ""
            return candidate, punct
    return "", ""


# PT-BR progress updates after a tool result. Match a concrete coding
# target, never arbitrary gerunds ("Criando filhos...", "Rodando bem.").
_DEV_VERB_LIST = (
    r"(?:criando|editando|adicionando|escrevendo|implementando|"
    r"aplicando|integrando|ligando|rodando|executando|testando|"
    r"gravando|salvando|chamando|atualizando|corrigindo|removendo|"
    r"movendo|renomeando)"
)
_DEV_PREFIX_PT = re.compile(
    r"^(?:agora|em\s+seguida)[,:]?\s+", re.IGNORECASE)
_DEV_VERB_PT = re.compile(
    r"^(?:(?:e|ou|depois|em\s+seguida)\s+)?(?:estou\s+)?"
    + _DEV_VERB_LIST + r"\b",
    re.IGNORECASE,
)
_DEV_ACTION_PT = re.compile(
    r"^(?:(?:agora|em\s+seguida)[,:]?\s+)?(?:estou\s+)?"
    + _DEV_VERB_LIST + r"\b",
    re.IGNORECASE,
)
# Target must start with a letter so version numbers ("3.12") do not match.
_DEV_TARGET_PT = re.compile(
    r"\s+(?:(?:o|a|os|as|um|uma|no|na|ao|em)\s+)?"
    r"(?:<code>|[A-Za-z_][\w./\\-]*(?:[/\\][\w.-]+|\.\w{1,8})\b|"
    r"(?:testes?|arquivos?|su[ií]te|patch|correç(?:ão|ões)|diff|pytest|build|lint)\b)",
    re.IGNORECASE,
)
_DEV_REPORT_PT = re.compile(
    r"\b(?:basta|poss[ií]vel|permite|podemos|consegui|"
    r"percebi|encontrei|obtive|terminou|passou|falh(?:ou|aram)|"
    r"passed|failed|\d+\s+(?:erros?|falhas?)|(?:erros?|falhas?)\s*:\s*\d+)\b",
    re.IGNORECASE,
)
# A conjugated verb anywhere in the announcement sentence marks a final
# report/explanatory clause ("Editando `x.py`, mantive Y." / "Rodando `ls`
# lista os arquivos"), not a pending progress update. Present-tense verbs
# that also appear in technical details (usa/tem/passa/funciona) are
# deliberately absent so "Criando `a.py`: helper que usa fake." still counts.
_DEV_FINITE_PT = re.compile(
    r"\b(?:mantive|cobri|corrigi|confirmei|adicionei|mudei|alterei|"
    r"ajustei|atualizei|removi|criei|escrevi|editei|apliquei|testei|"
    r"rodei|executei|validei|verifiquei|conferi|deixei|usei|fiz|"
    r"terminei|finalizei|consegui|percebi|encontrei|obtive|resolvi|"
    r"implementei|integrei|adaptei|melhorei|simplifiquei|reduzi|"
    r"aumentei|movi|renomeei|apaguei|limpei|publiquei|enviei|"
    r"ficou|ficaram|caiu|aumentou|usou|listou|gerou|apareceu|"
    r"funcionou|mostrou|passou|falhou|quebrou|resolveu|ajudou|"
    r"evitou|reduziu|manteve|terminou|continuou|começou|corrigiu|"
    r"adicionou|removeu|mudou|alterou|era|eram|foi|foram|será|"
    r"continua|depende|precisa|vale|segue|"
    r"lista|gera|aparece|mostra|falha|quebra|resolve|"
    r"ajuda|evita|reduz|corrige|explica|significa|impede|garante|"
    r"exibe|imprime|devolve|retorna|indica|representa|descreve|"
    r"contém|contem|cabe|leva|traz|torna|mantém|mantem|demora|"
    r"aumenta|diminui|cai|começa|termina|é|são|está|estão)\b",
    re.IGNORECASE,
)


def _dev_split_top_colon(text: str) -> tuple[str, str]:
    """Split at the first ':' outside parentheses and brackets."""
    depth = 0
    for i, ch in enumerate(text):
        if ch in "([{":
            depth += 1
        elif ch in ")]}" and depth:
            depth -= 1
        elif ch == ":" and not depth:
            return text[:i], text[i + 1:]
    return text, ""


def _dev_header_ok(header: str) -> bool:
    """Reject a top-level comma that opens a new main clause.

    "Editando `x.py`, mantive Y." is a final report; the comma after the
    gerund introduces a conjugated verb. A comma only continues the
    announcement when the next segment is another gerund step
    ("Criando `a.py`, editando `b.py`").
    """
    bare = re.sub(r"\([^)]*\)|\[[^\]]*\]|\{[^}]*\}", " ", header)
    if "," not in bare:
        return True
    for part in bare.split(",")[1:]:
        if not _DEV_VERB_PT.match(part.strip()):
            return False
    return True


def _dev_progress_after_edit(text: str) -> bool:
    """True when the last sentence is a pending dev progress announcement.

    Requires a concrete coding target and rejects final reports/explanations:
    conjugated verb anywhere in the sentence ("Editando `x.py`, mantive Y.",
    "Rodando `ls` lista os arquivos") or a top-level comma opening a new
    non-gerund clause.
    """
    line, _ = _last_sentence_with_punct(
        _strip_non_prose(text, inline=" <code> "))
    action = _DEV_ACTION_PT.match(line)
    if not action:
        return False
    if (_RESULT_RE.search(line) or _DEV_REPORT_PT.search(line)
            or _DEV_FINITE_PT.search(line)):
        return False
    target = _DEV_TARGET_PT.match(line, action.end())
    if not target:
        return False
    prefix = _DEV_PREFIX_PT.match(line)
    body = line[prefix.end() if prefix else 0:]
    header, _tail = _dev_split_top_colon(body)
    return _dev_header_ok(header)


_WORK_PT = (
    r"(?:conferir|verificar|checar|ler|testar|rodar|executar|validar|editar|"
    r"corrigir|analisar|revisar|implementar|aplicar|inspecionar)"
)
_NEXT_WORK_PT = re.compile(
    r"(?:^|[,;:]\s*|\b(?:e|mas|para|depois)\s+)"
    r"(?:(?:também|em seguida|agora)\s+)?"
    r"(?:(?:vou|vamos|preciso|precisamos)\s+(?:(?:de|primeiro|agora)\s+)?)?"
    + _WORK_PT + r"\b", re.I)
_WORK_CONTEXT_PT = re.compile(
    r"\b(?:pasta|diretório|projeto|repositório|arquivos?|código|readme|diff|"
    r"patch|testes?|suíte|pytest|build|lint|logs?|parser|scripts?|comandos?)\b", re.I)
_SEQUENCE_PT = re.compile(
    r"^(?:primeiro(?:\s+lugar)?|primeiramente|em primeiro lugar)(?:\s*[,.:]\s*|\s+)", re.I)
_NEED_WORK_PT = re.compile(
    r"^(?:preciso|precisamos)\s+(?:(?:de|primeiro|agora)\s+)?" + _WORK_PT + r"\b", re.I)


_GERUND_CLAUSE_PT = re.compile(
    r"^(?:verificando|conferindo|checando|lendo)\b[^,;:]*[,;:]\s*(\S.*)$", re.I)
_INTENT_CLAUSE_PT = re.compile(
    r"(?:^|[,;:]\s*|\b(?:e|mas|então|depois)\s+)"
    r"(?:(?:agora|em seguida|também)\s+)?(?:eu\s+)?"
    r"(?:vou|vamos|preciso|precisamos)\s+(?:[\w-]+(?:ar|er|ir)|pôr)\b", re.I)


def gerund_clause_pt(sentence: str) -> str:
    """Content following a Portuguese progress opener, if any."""
    sentence = _SEQUENCE_PT.sub("", _DEV_PREFIX_PT.sub("", sentence.strip(), count=1), count=1)
    match = _GERUND_CLAUSE_PT.match(sentence)
    return match.group(1) if match else ""


def diagnosis_prefix(text: str) -> str:
    """Keep a finding before an explicit follow-up, without its announcement."""
    clause = gerund_clause_pt(text)
    if not clause or re.search(r"[.!?…]\s+|[\"“”`]", clause):
        return ""
    intent = _INTENT_CLAUSE_PT.search(clause)
    if not intent or not clause[:intent.start()].strip() or not re.fullmatch(
            r"\s*[.!…]?", clause[intent.end():]):
        return ""
    return text.rstrip()[:-len(clause[intent.start():])].rstrip(" ,;:") + "."


_COMPOUND_PT = re.compile(
    r"^(?:(?:auditoria|auditando|análise|analisando|revisão|revisando)\b"
    r"[^!?;:\n]{0,260}?(?:\s*[—–:,]\s*|\s+-\s+)(?:agora\s+)?"
    r"(?:vou\s+(?:ler|verificar|conferir|analisar|examinar|revisar|inspecionar)|"
    r"verificando|conferindo|lendo|analisando|examinando|revisando|dou uma olhada)"
    r"|(?:(?:beleza|tá|ok|certo)[,!]\s+vou|bora|deixa eu)\s+"
    r"(?:ler|conferir|rodar|executar|verificar|testar|inspecionar)"
    r"|vou auditar)\b", re.I)


def compound_intent_pt(text: str) -> bool:
    """One prospective clause only; a finding or quoted example is not disposable."""
    if len(text) > 512:
        return False
    text = text.strip()
    intent = _COMPOUND_PT.match(text)
    return bool(intent and not re.search(r"[.!?]\s+|\n|[?;]", text)
                and not re.search(r"\berro\b", intent.group(), re.I)
                and not re.search(
                    r"\b(?:não|se quiser|se (?:você |voce |me )?(?:autorizar|permitir|aprovar)|"
                    r"concluíd[ao]|detectei|encontrei|falhou|já conferi|"
                    r"negad[ao]|bloquead[ao]|mas|porém|resultado|indisponível|"
                    r"constatei|achei|verifiquei|passaram|corrigi|identifiquei)\b", text, re.I))


_FILE_WORK = re.compile(
    r"^(?:agora[,:]?\s+)?(?:(?:vou|vamos)\s+(?:copiar|organizar|integrar|extrair|"
    r"separar|transferir|renomear|mover|duplicar)|"
    r"(?:estou\s+)?(?:copiando|organizando|extraindo|transferindo|renomeando|"
    r"movendo|separando|integrando|retomando))\b", re.I)
_FILE_TARGET = re.compile(
    r"<code>|\b(?:arquivos?|pastas?|diretórios?|cópias?|lotes?|estrutura|"
    r"destino|biblioteca|índices?|relatórios?|pacotes?|backups?)\b", re.I)


def _file_operation(text: str) -> bool:
    """A single file operation; never discard a following finding or condition."""
    if len(text) > 512 or any(c in text for c in ('\n', '?', '"', '“', '”', '```')):
        return False
    line = _strip_non_prose(text, inline=" <code> ").strip().strip("*_")
    if not _FILE_WORK.match(line) or not _FILE_TARGET.search(line):
        return False
    if re.search(r"[?!:;\n]|[.…]\s|\b(?:se|quando|caso|mas|porém|não|preciso|"
                 r"aguardando|autorização|permissão|erro|falhou|concluí|encontrei|"
                 r"copiei|verifiquei|identifiquei|terminei|descobri|notei|percebi|"
                 r"já|foi|foram|resultado|risco|bloqueio)\b", line, re.I):
        return False
    return all(re.match(r"^\s*(?:só cópia|sem (?:tocar|alterar|mover|apagar)|"
                        r"em lotes|apenas cópia)\b", part, re.I)
               for part in line.split(",")[1:])


def pending_file_work(text: str) -> bool:
    if _COPY_COMMITMENT.search(text):
        return True
    last, _ = _last_sentence_with_punct(_strip_non_prose(text, inline=" <code> "))
    return file_announcement_pt(last)


# Keep the scope small. A noun list alone is not a new instruction.
# Only a correlated continuation can reopen a turn on an implicit step.
_FILES_PT = r"(?:(?:os?|as?)\s+)?(?:arquivos?|pastas?|diretórios?|lotes?|cópias?|dados|itens)"
_BATCH_PT = r"(?:em\s+)?(?:lotes?|partes?|blocos?)(?:\s+(?:menores|pequenos|de\s+\d+))?"
_DOCUMENT_PT = r"(?:[ií]ndices?|relat[oó]rios?|manifestos?|invent[aá]rios?|checksums?)"
_FILE_STEP_PT = re.compile(
    r"(?:já já (?:eu )?copio|partindo (?:agora )?para a cópia (?:de|dos|das))\s+"
    + _FILES_PT + r"(?: (?:para|pra) (?:a |uma )?pasta(?: nova)?)?[.!…]*|"
    r"(?:(?:agora|em seguida|depois)[,:]?\s+(?:(?:os?|as?)\s+)?"
    + _DOCUMENT_PT + r"(?:\s+e\s+(?:os?\s+)?" + _DOCUMENT_PT + r")?"
    r"(?:\s+(?:para|pra) (?:voc[eê] )?(?:achar|localizar|encontrar|consultar)"
    r"(?: tudo)?(?: depois)?)?"
    r"|(?:retomando|continuando)\s+(?:(?:a cópia|o trabalho)\s+)?" + _BATCH_PT +
    r"|(?:copiando|organizando|separando)\s+" + _FILES_PT +
    r"(?:\s+" + _BATCH_PT + r")?"
    r"|(?:gerando|criando|atualizando)\s+(?:os?\s+)?" + _DOCUMENT_PT +
    r"(?:\s+e\s+(?:os?\s+)?" + _DOCUMENT_PT + r")?)"
    r"(?:,?\s+s[oó] c[oó]pia)?[.!…]*", re.I)
_COPY_ONLY_PT = re.compile(
    r"(?:(?:agora|em seguida)[,:]?\s+)?(?:vou|vamos)\s+"
    r"(?:copiar|organizar|separar)(?:\s+(?:" + _FILES_PT + r"|<code>))?"
    r"(?:\s+(?:para|pra|em|na|no)\s+(?:(?:uma?\s+)?(?:estrutura|pasta)"
    r"(?: nova)?\s+)?<code>)?(?:\s*(?:\+|e)\s+integrar (?:no|na|em) <code>"
    r"(?: e (?:na|no) (?:biblioteca |pasta )?<code>)?)?"
    r"(?:\s+" + _BATCH_PT + r")?(?:,?\s+s[oó] c[oó]pia)?[.!…]*", re.I)
_COPY_CONDITION_PT = re.compile(
    r"^(?:(?:agora|em seguida)[,:]?\s+)?(?:vou|vamos)\s+(?:copiar|organizar|separar)\b"
    r".*\b(?:se (?:voc[eê] |me )?(?:quiser|pedir|permitir|autorizar|aprovar|confirmar)|"
    r"caso (?:voc[eê] )?queira|quando (?:terminar|acabar|voc[eê])|assim que|depois que|"
    r"após a confirmação)\b", re.I)


def file_announcement_pt(text: str) -> bool:
    """Disposable only when the whole sentence is a plain file operation."""
    if len(text) > 512 or any(c in text for c in ('\n', '?', '"', '“', '”', '```')):
        return False
    plain = _INLINE_CODE_RE.sub("<code>", text.strip())
    return bool(file_locale.step(plain) or _FILE_STEP_PT.fullmatch(plain) or _COPY_ONLY_PT.fullmatch(plain)
                or _file_operation(text))


_FILE_QUERY_PT = re.compile(
    r"^\s*(?:(?:s[oó]|apenas|por favor)\s+)?"
    r"(?:qual|quais|quando|como|onde|por que|o que|explique|descreva|liste|"
    r"me (?:diga|explique)|what|when|how|why|explain|describe)\b", re.I)


def _implicit_file_step(text: str, user: str) -> bool:
    if not user.strip() or _FILE_QUERY_PT.match(user):
        return False
    last, _ = _last_sentence_with_punct(_strip_non_prose(text, inline="<code>"))
    if file_locale.step(last) == "batch":
        return file_locale.implicit_allowed(user)
    # Keep any scope restriction visible, even if the action is still pending.
    if len(last) > 512 or "?" in last:
        return False
    scope = re.split(r",\s+sem (?:tocar|alterar|modificar|apagar|mover)\b",
                     last, maxsplit=1, flags=re.I)
    if len(scope) > 1 and re.search(
            r"[,;:]|\b(?:mas|porém|terminei|concluí|falhou|parei|bloqueado)\b",
            scope[1], re.I):
        return False
    return bool(_FILE_STEP_PT.fullmatch(scope[0]))


_COPY_COMMITMENT = re.compile(
    r"(?:^|(?<=[.!?])\s+)(?:agora é só copiar " + _FILES_PT +
    r"(?: para a pasta nova)?\.\s+vou fazer isso já|"
    r"(?:(?:bora|deixa eu|partiu|vou já|ok, vou) copiar|copio já|"
    r"(?:já|agora) copio|(?:tô|beleza,) copiando) " + _FILES_PT +
    r"(?: para a pasta nova)?(?: agora)?)[.!…]*\s*$", re.I)
COURTESY_OPENERS = ("claro", "entendido", "perfeito", "sure", "of course", "got it")
_COURTESY = re.compile(r"^(?:" + "|".join(COURTESY_OPENERS) + r")[,!:.]\s+", re.I)
_DEFERRED = re.compile(
    r"^i(?: will|['’]ll)\s+(?:not|never)\b|"
    r"\b(?:if you (?:approve|authorize|allow)|when you approve|"
    r"mas não (?:agora|tenho permissão)|só (?:se|quando) você (?:aprovar|autorizar))\b", re.I)
_SHORT_PROGRESS = re.compile(
    r"(?:um instante,? estou pesquisando|só um segundo,? já te respondo|"
    r"(?:agora )?(?:estou )?(?:gravando|salvando|escrevendo|finalizando) (?:os? |uns |um )?"
    r"(?:relat[oó]rio|arquivo|documento)s?(?: completos?| detalhados?| fina(?:l|is))?(?: da parte \d+)?"
    r"(?: agora(?: mesmo)?| (?:no|em) disco| com (?:os )?(?:achados|resultados)(?:, severidade)?(?: e reproduções)?)?|"
    r"(?:estou )?(?:verificando|analisando|analisarei) (?:o |os )?(?:arquivos?|logs?|testes?)"
    r"(?: agora)?|executarei (?:os )?testes(?: agora)?|"
    r"(?:(?:i am|i['’]m) )?(?:writing|editing|creating|saving) "
    r"(?:(?:the |a )?(?:full |final )?(?:report|file|test suite)|[\w./\\-]+\.[a-z0-9]{1,8})(?: now)?|"
    r"(?:(?:i am|i['’]m) )?checking (?:the )?(?:file|log|tests?) now|"
    r"(?:voy a (?:revisar|verificar)|estoy (?:revisando|verificando)) (?:el )?(?:archivo|registro)(?: ahora)?|"
    r"je (?:vais vérifier|vérifie) le fichier(?: maintenant)?|"
    r"ich (?:werde die datei prüfen|prüfe die datei)|"
    r"(?:verificherò|sto verificando) il file|我来检查文件|ファイルを確認します)[.!…。！]*", re.I)


_ARTIFACT_WRITE = re.compile(
    r"(?:escrevendo|gravando|i will write|writing) (?:`[^`\n]{1,200}`|[\w./\\-]+\.[a-z0-9]{1,8})"
    r" (?:na cópia isolada|in the isolated copy)[.!…]*|"
    r"(?:writing|creating|saving) (?:the |a )?(?:new )?(?:matrix|report|test suite|script)"
    r"(?: \(offline (?:fake|mock) provider\))? (?:in|to) "
    r"(?:`[^`\n]{1,200}`|[\w./\\-]+\.[a-z0-9]{1,8})(?: in copy \d+)?[.!…]*|"
    r"(?:estou )?(?:escrevendo|criando|gravando|salvando|montando) "
    r"(?:(?:a|o|uma?) )?(?:nov[ao] )?(?:matriz|relatório|suíte|bateria|script)"
    r"(?: de (?:testes|regressão|cenários|validação))?(?: nov[ao]| final| complet[ao])?"
    r"(?: \((?:provedor|backend) (?:falso|simulado)(?: offline)?\))?"
    r" (?:em|no arquivo|na pasta) (?:`[^`\n]{1,200}`|[\w./\\-]+\.[a-z0-9]{1,8})"
    r"(?: na cópia \d+)?[.!…]*", re.I)
_RESUMED_STEP = re.compile(
    r"checking (?:the )?(?:gateway|state|progress|environment)|"
    r"(?:creating|writing|editing) (?:the )?(?:tests?|matrix|file|report)(?: in smaller parts)?|"
    r"running (?:pytest|the tests)|"
    r"(?:verificando|conferindo) (?:o )?(?:gateway|estado|progresso|ambiente)|"
    r"(?:criando|escrevendo|editando) (?:o |os |a )?(?:testes?|arquivo|matriz)(?: em partes menores)?|"
    r"(?:rodando|executando) (?:pytest|os testes|a suíte)|"
    r"(?:gravando|salvando|escrevendo) (?:o )?relatório", re.I)


def progress_notice(text: str) -> bool:
    plain = _COURTESY.sub("", text.strip(), count=1)
    if re.fullmatch(r"(?:gravando|salvando|escrevendo) (?:o )?(?:`[^`\n]{1,180}`|"
                    r"[\w./\\-]+\.(?:md|txt|json|csv|py)) e (?:conferindo|verificando)"
                    r"(?: (?:em|no) disco)?[.!…]*", plain, re.I):
        return True
    if _ARTIFACT_WRITE.fullmatch(plain):
        return True
    resume = re.fullmatch(r"(?:retomando (?:do ponto salvo|a tarefa|o trabalho)|"
                          r"resuming from the saved checkpoint): (.{1,450})", plain, re.I)
    if resume:
        steps = re.split(r",\s+|\s+(?:e|and)\s+", resume[1].rstrip(".!…"), flags=re.I)
        return all(_RESUMED_STEP.fullmatch(step) for step in steps)
    if re.fullmatch(r"(?:verificando|conferindo) (?:as |os )?(?:conftest/fixtures|fixtures|testes|arquivos)"
                    r" antes de (?:escrever|criar|rodar) (?:a |os )?(?:matriz(?: sintética)?|testes|suíte)[.!…]*",
                    plain, re.I):
        return True
    return bool(_SHORT_PROGRESS.fullmatch(plain) or _COPY_COMMITMENT.fullmatch(plain))


def detect_promise(text: str) -> bool:
    """Return True if the last relevant sentence announces a pending action.

    Inspect the last sentence after stripping standalone wait notices,
    code fences, inline code, and quoted spans. Interrogatives,
    result claims, and everyday-life verbs are excluded.
    """
    if not text or not text.strip():
        return False
    if _ARTIFACT_WRITE.fullmatch(text.strip()) or ("`" in text and progress_notice(text)):
        return True  # preserve a backtick-delimited destination
    cleaned = _strip_non_prose(text).replace("**", "").replace("__", "")
    last, punct = _last_sentence_with_punct(cleaned)
    if not last:
        return False
    if "?" in punct or last.endswith("?"):
        return False
    last = _COURTESY.sub("", last, count=1)
    if _DEFERRED.search(last):
        return False
    if progress_notice(last):
        return True
    if _COPY_CONDITION_PT.match(last):
        return False
    if file_locale.step(last) == "copy" or ("`" in text and file_locale.step(
            _last_sentence_with_punct(_strip_non_prose(text, inline="<code>"))[0]) == "copy"):
        return True
    if re.match(r"^i(?:['’]ll| will) copy\b.*\b(?:if|when|once|after approval)\b", last, re.I):
        return False
    if compound_intent_pt(last):
        return True
    if _PAST_TENSE_RE.match(last):
        # completed check is evidence of the result, not an announcement
        return False
    last = _DEV_PREFIX_PT.sub("", last, count=1)
    # Sequence markers are not a commitment by the speaker. Classify the
    # following clause with the same intent checks as a standalone sentence.
    last = _SEQUENCE_PT.sub("", last, count=1)
    if _EVERYDAY_EXCLUSION_RE.search(last):
        return bool(_WORK_CONTEXT_PT.search(last) and _NEXT_WORK_PT.search(last))
    clause = gerund_clause_pt(last)
    if clause:
        # A gerund can introduce a finding. Require evidence of continuing
        # work in the second clause instead of enumerating reporting verbs.
        if _INTENT_CLAUSE_PT.search(clause) or _NEED_WORK_PT.match(clause):
            return True
        return bool(_DEV_VERB_PT.match(clause) or re.match(
            r"^(?:e\s+)?(?:verificando|conferindo|checando|lendo)\b|"
            r"^(?:aguarde|um instante|já volto|por favor aguarde)\b", clause, re.I))
    if _NEED_WORK_PT.match(last):
        return not re.search(r"\b(?:mas não vou|sem executar)\b", last, re.I)
    if re.match(r"^running\b", last, re.I) and re.search(
            r"\b(?:passed|failed|takes|shows|returns|is|was)\b", last, re.I):
        return False
    if _PROMISE_START_RE.search(last):
        # promise-start wins over embedded result words: "Vou verificar
        # se os testes passaram." announces a pending verification
        tail = last.rsplit(":", 1)[-1].strip()
        if ":" in last and _RESULT_RE.search(tail):
            # "Vou te explicar o resultado: os 12 testes passaram."
            # - the pending part after the colon is a completed outcome
            return False
        return True
    if _DEV_ACTION_PT.match(last):
        # Inline code can be the object of "Criando". Keep the placeholder
        # only on this path. Do not inspect commands or paths inside it.
        return _dev_progress_after_edit(text)
    # result claims and neutral sentences are not promises
    return False


def _norm_echo_text(text: str) -> str:
    return (text or "").replace("\r\n", "\n").strip()


def is_explicit_echo(response_text: str, user_text: str) -> bool:
    """Return True only when user_text explicitly asks to copy/repeat a phrase
    and response_text matches that exact requested phrase."""
    resp = _norm_echo_text(response_text)
    user = _norm_echo_text(user_text)
    if not resp or not user:
        return False

    described = _ECHO_DESCRIBED_RE.fullmatch(user)
    if described:
        target = described.group("plain") or described.group("curly")
        return resp == _norm_echo_text(target)

    m = _ECHO_DIRECTIVE_QUOTED_RE.match(user)
    if m:
        target = (
            m.group("fenced")
            or m.group("tick")
            or m.group("dq")
            or m.group("cdq")
            or m.group("sq")
            or m.group("csq")
            or ""
        )
        tail = m.group("tail") or ""
        if not _ECHO_BENIGN_TAIL_RE.match(tail):
            return False
        # Inspect only the directive prefix before the quoted target.
        prefix = user[: m.start("tail")]
        for grp in ("fenced", "tick", "dq", "cdq", "sq", "csq"):
            if m.group(grp) is not None:
                prefix = user[: m.start(grp)]
                break
        if not (_ECHO_STRONG_COPY_RE.match(prefix) or _ECHO_EXACTNESS_RE.search(prefix)):
            return False
        return resp == _norm_echo_text(target)

    m = _ECHO_DIRECTIVE_UNQUOTED_RE.match(user)
    if m:
        prefix = user[: m.start("target")]
        target = m.group("target") or ""
        if not (_ECHO_STRONG_COPY_RE.match(prefix) or _ECHO_EXACTNESS_RE.search(prefix)):
            return False
        return resp == _norm_echo_text(target)

    return False


_NO_ACTION = re.compile(
    r"\b(?:(?:revogo|retiro|cancelo) (?:a )?(?:minha )?(?:autoriza[çc][ãa]o|permiss[ãa]o)|"
    r"deixo de autorizar|(?:ap[oó]s|aguarde|espere)(?: pela)? (?:a )?(?:minha )?confirma[çc][ãa]o|"
    r"(?:after|wait for) (?:my )?confirmation|"
    r"n[ãa]o (?:autorizo|continue|prossiga)|i (?:revoke|withdraw) (?:my )?(?:authorization|permission)|"
    r"(?:authorization|permission) (?:is |has been )?(?:revoked|withdrawn)|i (?:do not|don't) authorize|"
    r"do not continue)\b|"
    r"\b(?:sem executar|(?:s[oó]|apenas) planej(?:e|ar)|n[aã]o (?:execute|rode|"
    r"aja|use ferramentas|fa[çc]a nada)|aguarde (?:minha )?(?:aprova|autoriza)[çc][ãa]o|"
    r"do not (?:execute|run|use tools|act)|don['’]t (?:execute|run|use tools)|plan only)\b", re.I)
_AWAIT_APPROVAL = re.compile(
    r"\b(?:(?:ap[oó]s|com|mediante|aguardando|preciso d[ae]) (?:a )?(?:sua )?"
    r"(?:aprovaç[ãa]o|permiss[ãa]o|autorizaç[ãa]o)|se voc[eê] (?:autorizar|aprovar|permitir)|"
    r"posso (?:prosseguir|executar|continuar)\s*\?|(?:with|after|pending) (?:your )?approval\b)",
    re.I)


_NO_CHANGES = re.compile(
    r"\b(?:n[aã]o\s+(?:fa[çc]a\s+(?:nenhuma\s+)?altera[çc](?:[aã]o|[oõ]es)|"
    r"(?:altere|modifique)\b)|(?:somente|apenas)\s+leitura|read-only)\b", re.I)


def _current_restrictions(user: str) -> str:
    prompt = file_locale.restriction_text(user or "", _strip_non_prose(user or ""))
    # Only remove an explicitly revoked, historical clause. A generic
    # "autorizo" must never cancel a separate restriction in the same request.
    prompt = re.sub(
        r"(?:^|(?<=[.!;]))\s*(?:a restrição de somente leitura (?:foi (?:removida|revogada)|acabou)|"
        r"revogo (?:a )?restrição de somente leitura|"
        r"não é mais somente leitura|somente leitura não vale mais|"
        r"não vale mais a restrição de somente leitura|deixo de exigir somente leitura|"
        r"the read-only restriction has been lifted|read-only is lifted|"
        r"i revoke the read-only restriction)[.!;,]\s*"
        r"(?=(?:agora )?(?:autorizo (?:a edição(?: dos arquivos)?|alterações|o uso de ferramentas|editar(?: os arquivos)?)|"
        r"pode (?:editar(?: os arquivos)?|fazer alterações)|edite os arquivos|(?:you may )?edit files|"
        r"i authorize (?:edits|changes|tool use))(?: agora| now)?\s*(?:[.!;]|$))", " ", prompt)
    prompt = re.sub(
        r"(?:^|(?<=[.!;]))\s*(?:autorizo alterações e revogo a restrição de somente leitura|"
        r"autorizo executar;\s*não aguarde minha aprovação)(?=[.!;]|$)", " ", prompt)
    return re.sub(r"^após (?:a )?minha aprovação anterior,\s*(?=execute agora\b)", "", prompt)


def changes_forbidden(user: str) -> bool:
    prompt = _current_restrictions(user)
    return bool(_NO_CHANGES.search(prompt) or file_locale.READ_ONLY.search(prompt))


def requires_permission(user: str, answer: str) -> bool:
    prompt = _current_restrictions(user)
    reply = file_locale.normalize(_strip_non_prose(answer or ""))
    return bool(_NO_ACTION.search(prompt) or _NO_CHANGES.search(prompt) or
                file_locale.READ_ONLY.search(prompt) or file_locale.NO_EXEC.search(prompt) or
                file_locale.APPROVAL.search(prompt) or file_locale.APPROVAL.search(reply) or
                _AWAIT_APPROVAL.search(reply))


def redundant_confirmation(user: str, answer: str) -> bool:
    """Only an unconditional go-ahead and a bare repeat of the same question."""
    return bool(re.fullmatch(
        r"(?:autorizo (?:explicitamente )?(?:executar(?: os testes(?: e editar arquivos)?)?|a execução(?: dos testes)?)|"
        r"pode executar|i authorize (?:execution|you to run the tests))(?: agora| now)?[.!]*",
        user.strip(), re.I)
        and re.fullmatch(r"(?:posso (?:executar|prosseguir)\s*\?|aguardando sua (?:autorização|confirmação)[.…]*|"
                         r"may i execute\s*\?|waiting for your authorization[.…]*)",
                         answer.strip(), re.I))


def _is_pending_promise(a: Attempt) -> bool:
    return (
        a.tools_available
        # detect_promise already ignores code. A trailing example cannot
        # discharge a promise made in the surrounding prose.
        and (detect_promise(a.text) or (a.after_tool and _implicit_file_step(a.text, a.user_text)))
        and not (pending_file_work(a.text) and file_locale.example_request(a.user_text))
        and not requires_permission(a.user_text, a.text)
        and not a.saw_tool_result
        and not a.in_progress
        and not is_explicit_echo(a.text, a.user_text)
    )


def _is_missing_proof(a: Attempt) -> bool:
    return a.claims_result and not a.saw_tool_result


def _has_delivery_content(a: Attempt) -> bool:
    return bool(a.text.strip()) or a.saw_media


def decide(a: Attempt, attempts_used: int) -> tuple[str, str]:
    """Decide the next action for an attempt in fixed priority order.

    Returns (action, reason) where action is one of:
    cancel, verify_state, forward, wait, blocked, incomplete, deliver, recover.

    Trade-off note: when tools_available is True, a sentence that matches
    detect_promise without saw_tool_result triggers recover (accepted residual
    if a user asks a non-tool question while tools are enabled).
    """
    if a.client_gone or a.status in _CANCELLED_STATUSES:
        return ("cancel", "client_gone_or_cancelled")
    if a.writing_uncertain:
        return ("verify_state", "writing_uncertain")
    if a.tool_calls > 0:
        if requires_permission(a.user_text, ""):
            return ("blocked", "permission_required")
        return ("forward", "tool_calls")
    if a.in_progress:
        return ("wait", "in_progress")
    if a.blocked:
        return ("blocked", "blocked")
    if a.truncated or a.status not in _VALID_RUN_STATUSES:
        return ("incomplete", "truncated_or_failed")
    if (a.tools_available and not a.saw_media and not a.saw_tool_result
            and redundant_confirmation(a.user_text, a.text)):
        return (("recover", "pending_promise") if attempts_used == 0
                else ("incomplete", "orcamento esgotado"))
    if (a.tools_available and requires_permission(a.user_text, a.text)
            and (not a.text.strip() or detect_promise(a.text) or a.status == "interrupted"
                 or _is_missing_proof(a))):
        return ("blocked", "permission_required")

    has_content = _has_delivery_content(a)
    pending_promise = _is_pending_promise(a)
    missing_proof = _is_missing_proof(a)

    if a.status == "completed" and has_content and not pending_promise and not missing_proof:
        return ("deliver", "valid_delivery")

    if attempts_used < MAX_RECOVERY_ATTEMPTS:
        if pending_promise:
            return ("recover", "pending_promise")
        if missing_proof:
            return ("recover", "missing_proof")
        if a.status == "interrupted":
            return ("recover", "interrupted")
        return ("recover", "empty_delivery")

    return ("incomplete", "orcamento esgotado")


def _validity_score(a: Attempt) -> float:
    """Rank attempt validity from 3 (best) to 0 (empty).

    3: complete valid deliverable (deliver-able) or ready media
    2: complete with pending promise or missing proof
    1: truncated, interrupted, or non-completed with content
    0: empty

    P6: an attempt whose text overflowed the buffer cap scores half a
    point below a clean attempt of the SAME level (e.g. 2.5 vs 3), so
    pick_best prefers a clean recovery over a longer overflowed prefix
    instead of letting length win the tie. The penalty never demotes
    across levels: an overflowed completed attempt (2.5) still beats a
    clean promise (2), and an overflowed attempt still wins when it is
    the only candidate — the review layer, not this score, decides
    that overflow never counts as a verdict (R1/G06).
    """
    has_content = _has_delivery_content(a)
    if not has_content:
        return 0.0
    if a.saw_media:
        # ready media is a real deliverable (guide: deliver without
        # rescue) even with done interrupted - it must not lose to a
        # competing promise attempt (regression D of the review)
        base = 3.0
    elif a.truncated or a.status != "completed":
        base = 1.0
    elif _is_pending_promise(a) or _is_missing_proof(a):
        base = 2.0
    else:
        base = 3.0
    return base - 0.5 if a.overflow else base


def pick_best(cur: Optional[Attempt], new: Attempt) -> Attempt:
    """Select the better Attempt by validity score, then text length.

    Always returns a whole Attempt instance without mixing fields.
    On equal validity score, replaces cur only if len(new.text) > len(cur.text).
    Overflow is already priced into the score (see _validity_score):
    a clean attempt beats an overflowed one of the same level at any
    length, while an overflowed attempt remains selectable when no
    clean candidate exists.
    """
    if cur is None:
        return new
    cur_score = _validity_score(cur)
    new_score = _validity_score(new)
    if new_score > cur_score:
        return new
    if new_score == cur_score and len(new.text) > len(cur.text):
        return new
    return cur
