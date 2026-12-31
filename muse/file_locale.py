"""Narrow file-operation vocabulary. Never use tool output to select a locale."""
import re
import unicodedata
from typing import NamedTuple


def normalize(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().replace("’", "'").split())


READ_ONLY = re.compile(
    r"\b(?:read only|solo lectura|sólo lectura|lecture seule|nur lesezugriff|nur lesen|"
    r"schreibgeschützt|sola lettura|solo lettura|do not (?:modify|change)|don['’]t (?:modify|change)|no modifiques?|"
    r"ne modifie[rz]? (?:rien|pas)|non modificare|nichts ändern)\b|只读|唯讀|不要修改|読み取り専用|変更しない",
    re.I)
NO_EXEC = re.compile(
    r"\b(?:n[aã]o copi(?:e|ar)|sem copiar|never copy|no copying|no copiar|sin copiar|"
    r"ne pas (?:copier|executer)|interdit de copier|kopieren verboten|keine dateien kopieren|"
    r"vietato copiare|non copiate)\b|(?:不得|禁止|不要|请勿)(?:复制|拷贝)|コピー禁止|"
    r"\b(?:no (?:ejecutes?|ejecutar|uses? herramientas|copies)|"
    r"n['’]exécute[z]? (?:rien|pas)|ne pas exécuter|ne copie[z]? pas|"
    r"führe[n]? (?:sie )?nichts aus|nichts ausführen|nicht (?:ausführen|kopieren)|"
    r"non (?:eseguire|usare strumenti|copiare)|do not copy|don['’]t copy)\b|"
    r"don’t (?:execute|run|use tools)|(?:不要|请勿|禁止)(?:执行|复制|使用工具)|"
    r"(?:実行|コピー)しない|ツールを使わない", re.I)

APPROVAL = re.compile(
    r"\b(?:(?:após|aguarde) (?:a )?minha aprovação|(?:after|wait for) my approval|"
    r"(?:tras|espera|después de) (?:mi|tu|su) aprobación|"
    r"(?:après|attends?|attendez) (?:mon|ton|votre) approbation|"
    r"nach (?:meiner|deiner|ihrer) genehmigung|(?:dopo|attendi) la (?:mia|tua|sua) approvazione)\b|"
    r"(?:等待|经)(?:我|你|您)的?批准|承認後|承認を待")

_EXAMPLE = re.compile(
    r"^(?:(?:please|por favor|s'il vous plaît|bitte|per favore)[, ]+)?"
    r"(?:translate|traduza|traduce|traduis|traduisez|übersetze|traduci|expliquez|explica|"
    r"erkläre|spiega|repeat exactly|repite exactamente|répétez exactement)\b|"
    r"^(?:请)?(?:翻译|解释|翻訳|説明)|(?:を翻訳して|を説明して)[。.!！]?$")


def example_request(prompt):
    return bool(_EXAMPLE.search(normalize(prompt[:2048])))


_ENDORSED = re.compile(
    r"^(?:siga (?:isto|esta instrução)|follow (?:this|this instruction)|sigue esto|"
    r"suis cette instruction|befolge diese anweisung|segui questa istruzione|"
    r"遵循以下指令|次の指示に従ってください)\s*[:：]\s*[\"“「«](.{1,512}?)[\"”」»]")


def restriction_text(prompt, prose):
    match = _ENDORSED.match(normalize(prompt[:1024]))
    return normalize(prose) + (" " + match[1] if match else "")

_HINTS = (
    ("ja", r"[\u3040-\u30ff]|読み取り専用"),
    ("zh", r"[\u4e00-\u9fff]"),
    ("pt", r"\b(?:arquivos?|ficheiros?|leia|somente leitura|apenas leitura|não|você|pastas?)\b"),
    ("es", r"\b(?:archivos?|ficheros?|carpetas?|s[oó]lo lectura|no ejecutes?|no copies|copia los)\b"),
    ("fr", r"\b(?:fichiers?|dossiers?|copiez|lecture seule|n'exécutez?|ne pas exécuter)\b"),
    ("de", r"\b(?:datei(?:en)?|kopiere[n]?|lesezugriff|nur lesen|führe[n]?|ausführen)\b"),
    ("it", r"\b(?:copia i|copiare|i file|sol[ao] lettura|non eseguire|cartelle)\b"),
    ("en", r"\b(?:copy|files|folders|read[ -]only|do not (?:execute|modify|change|run)|don't execute)\b"),
)
_HINTS = tuple((code, re.compile(pattern)) for code, pattern in _HINTS)


def language(prompt):
    if not isinstance(prompt, str):
        return "pt"
    prompt = normalize(re.sub(r'`[^`]*`|"[^"]*"|“[^”]*”', ' ', prompt[:2048]))
    return next((code for code, hint in _HINTS if hint.search(prompt)), "pt")


OPENERS = ("i'll", "i’ll", "i will", "resuming", "continuing", "voy a", "retomando",
           "reanudando", "je vais", "reprise", "je reprends", "ich werde", "fortsetzung",
           "ich mache", "copierò", "riprendo", "riprendendo", "我", "分成", "继续", "正在",
           "分", "按", "以", "ora copio", "これから", "ファイル", "小さ", "より小さ", "コピー")
_COPY = re.compile(
    r"(?:(?:i'll|i will) copy (?:the )?files|voy a copiar (?:los )?archivos|"
    r"je vais copier (?:les )?fichiers|ich werde (?:die )?dateien kopieren|"
    r"(?:copierò|ora copio) (?:i )?file|我(?:来|将|会|要|现在就|打算)复制(?:这些|所有)?文件|"
    r"(?:これから)?ファイルをコピーします)"
    r"(?: (?:to|a|dans|in|nach) <code>)?")
_BATCH = re.compile(
    r"(?:(?:resuming|continuing) in smaller batches|(?:retomando|reanudando) en lotes (?:menores|más pequeños)|"
    r"(?:reprise|je reprends) (?:par|en) (?:(?:plus )?petits lots|lots plus petits)|"
    r"(?:fortsetzung|ich mache) in kleineren (?:gruppen|chargen|paketen|blöcken)(?: weiter)?|"
    r"(?:riprendo|riprendendo) in lotti più piccoli|"
    r"(?:分成|分|按|以)(?:更小|较小)的?批次继续(?:处理|复制)?|"
    r"(?:より)?小さ(?:な|い)バッチで(?:再開|続行)します)")
_QUERY = re.compile(r"^(?:what|how|which|when|why|explain|describe|¿?cómo|¿?qué|"
                    r"comment|quel(?:le)?|wie|was|come|quale)\b|^(?:如何|怎么|どの|何)")


def step(text):
    if len(text) > 512:
        return ""
    text = normalize(text).rstrip(".!…。！")
    if _COPY.fullmatch(text):
        return "copy"
    return "batch" if _BATCH.fullmatch(text) else ""


def implicit_allowed(prompt):
    return bool(prompt.strip() and not prompt.rstrip().endswith(("?", "？"))
                and not _QUERY.search(normalize(prompt[:512])))


_COPY_REPORT = re.compile(
    r"^(?:i (?:have )?copied (?:the )?files|copié los archivos|j'ai copié les fichiers|"
    r"ich habe die dateien kopiert|ho copiato i file|我(?:已经|已)?复制了(?:这些)?文件|"
    r"ファイルをコピーしました)(?:[.!。！]|$)")
_REPORT_BREAK = re.compile(r"[\r\n]+|(?<=[.!?;:,])[\t ]+|(?<=[。！？：；，])")


def copy_report(text, pt_claim=None):
    """Only used if the promised action had no invoke in the recovery round."""
    start = 0
    for boundary in _REPORT_BREAK.finditer(text):
        line = normalize(text[start:boundary.start()].replace("**", ""))
        if _COPY_REPORT.match(line) or (pt_claim and pt_claim.match(line)):
            return True
        start = boundary.end()
    line = normalize(text[start:].replace("**", ""))
    return bool(_COPY_REPORT.match(line) or (pt_claim and pt_claim.match(line)))


_TIMEOUT = re.compile(
    r"^(?:(?:error|erreur|fehler|errore|错误|エラー)[:：]\s*)?"
    r"(?:(?:el )?comando agotó el tiempo de espera(?: después de \d+ segundos?)?|"
    r"(?:la )?commande a dépassé le délai(?: après \d+ secondes?)?|"
    r"befehl nach \d+ sekunden?: zeitlimit überschritten|"
    r"comando interrotto per timeout(?: dopo \d+ secondi)?|"
    r"命令在\s*\d+\s*秒后超时|コマンドは\s*\d+\s*秒後にタイムアウトしました|"
    r"tiempo de espera (?:agotado|excedido)|délai (?:d'attente )?(?:dépassé|expiré)|"
    r"zeit(?:limit überschritten|überschreitung)|tempo (?:di attesa )?(?:scaduto|esaurito)|"
    r"(?:操作|命令|执行)?超时|(?:コマンドが)?タイムアウト(?:しました)?)(?:$|[.!。:：])")


def timeout(text):
    return bool(_TIMEOUT.match(normalize(text[:512])))


class Messages(NamedTuple):
    incomplete: str
    unknown: str
    blocked: str


_NOTES = {
    "en": Messages("Execution was not confirmed after two attempts.", "Outcome uncertain. Check the destination before retrying.", "Action not authorized. No tool was called."),
    "es": Messages("La ejecución no se confirmó tras dos intentos.", "Resultado incierto. Comprueba el destino antes de repetir.", "Acción no autorizada. No se llamó a ninguna herramienta."),
    "fr": Messages("Exécution non confirmée après deux tentatives.", "Résultat incertain. Vérifiez la destination avant de réessayer.", "Action non autorisée. Aucun outil appelé."),
    "de": Messages("Ausführung nach zwei Versuchen nicht bestätigt.", "Ergebnis ungewiss. Prüfen Sie vor einem erneuten Versuch das Ziel.", "Aktion nicht autorisiert. Kein Werkzeug aufgerufen."),
    "it": Messages("Esecuzione non confermata dopo due tentativi.", "Esito incerto. Controlla la destinazione prima di riprovare.", "Operazione non autorizzata. Nessuno strumento chiamato."),
    "zh": Messages("尝试两次后仍未确认执行结果。", "结果不确定。重试前请检查目标位置。", "操作未获授权，未调用工具。"),
    "ja": Messages("2回試みましたが、実行を確認できませんでした。", "結果は不明です。再試行の前にコピー先を確認してください。", "操作が許可されていないため、ツールは呼び出していません。"),
}


_READ_NOTES = {
    "en": "Read-only access cannot be guaranteed. No tool was called.",
    "es": "No se puede garantizar el acceso de solo lectura. No se llamó a ninguna herramienta.",
    "fr": "La lecture seule ne peut pas être garantie. Aucun outil appelé.",
    "de": "Reiner Lesezugriff ist nicht gewährleistet. Kein Werkzeug aufgerufen.",
    "it": "Impossibile garantire la sola lettura. Nessuno strumento chiamato.",
    "zh": "无法保证只读操作，未调用工具。",
    "ja": "読み取り専用の保証がないため、ツールは呼び出していません。",
}


def note(locale, kind, default):
    if kind == "read":
        return "[gateway] " + _READ_NOTES[locale] if locale in _READ_NOTES else default
    messages = _NOTES.get(locale)
    return "[gateway] " + getattr(messages, kind) if messages else default
