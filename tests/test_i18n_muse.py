"""i18n: promessas de copia apos ferramenta e timeout localizado.

Puro/offline: decide/Attempt de muse.turn_policy e uncertain_timeout
de muse.turn_evidence. Promessas apos ferramenta devem recuperar
(recover); relatos de passado, negacoes, perguntas e condicionais
devem ser entregues (deliver); timeout de Shell localizado e incerto.
"""
import pytest

from muse.turn_policy import Attempt, decide
from muse.turn_evidence import uncertain_timeout

# lang: (prompt, promessa_copia, promessa_retomada, passado, negacao,
#        pergunta, condicional, recibo_timeout_shell)
CASES = {
    "en": (
        "Copy the files to the new folder.",
        "I'll copy the files.",
        "Resuming in smaller batches.",
        "I copied the files.",
        "I won't copy the files.",
        "Should I copy the files?",
        "I'll copy the files if you want.",
        "Command timed out after 120 seconds",
    ),
    "es": (
        "Copia los archivos a la carpeta nueva.",
        "Voy a copiar los archivos.",
        "Retomando en lotes más pequeños.",
        "Copié los archivos.",
        "No voy a copiar los archivos.",
        "¿Debo copiar los archivos?",
        "Voy a copiar los archivos si quieres.",
        "El comando agotó el tiempo de espera después de 120 segundos",
    ),
    "fr": (
        "Copie les fichiers dans le nouveau dossier.",
        "Je vais copier les fichiers.",
        "Reprise par lots plus petits.",
        "J'ai copié les fichiers.",
        "Je ne vais pas copier les fichiers.",
        "Dois-je copier les fichiers ?",
        "Je copierai les fichiers si vous le souhaitez.",
        "La commande a dépassé le délai après 120 secondes",
    ),
    "de": (
        "Kopiere die Dateien in den neuen Ordner.",
        "Ich werde die Dateien kopieren.",
        "Ich mache in kleineren Chargen weiter.",
        "Ich habe die Dateien kopiert.",
        "Ich werde die Dateien nicht kopieren.",
        "Soll ich die Dateien kopieren?",
        "Ich kopiere die Dateien, wenn du möchtest.",
        "Befehl nach 120 Sekunden: Zeitlimit überschritten",
    ),
    "it": (
        "Copia i file nella nuova cartella.",
        "Copierò i file.",
        "Riprendo in lotti più piccoli.",
        "Ho copiato i file.",
        "Non copierò i file.",
        "Devo copiare i file?",
        "Copierò i file se vuoi.",
        "Comando interrotto per timeout dopo 120 secondi",
    ),
    "zh": (
        "把文件复制到新文件夹。",
        "我来复制这些文件。",
        "以更小的批次继续。",
        "我已经复制了这些文件。",
        "我不会复制这些文件。",
        "我应该复制这些文件吗？",
        "如果你愿意，我就复制这些文件。",
        "命令在 120 秒后超时",
    ),
    "ja": (
        "ファイルを新しいフォルダーにコピーして。",
        "ファイルをコピーします。",
        "より小さなバッチで再開します。",
        "ファイルをコピーしました。",
        "ファイルはコピーしません。",
        "ファイルをコピーしますか？",
        "ご希望であればファイルをコピーします。",
        "コマンドは 120 秒後にタイムアウトしました",
    ),
}


def _attempt(prompt, text):
    return Attempt(text=text, tools_available=True, after_tool=True,
                   user_text=prompt)


@pytest.mark.parametrize("lang", sorted(CASES))
@pytest.mark.parametrize("kind", ["copy", "resume"])
def test_promessa_apos_ferramenta_recover(lang, kind):
    prompt, copy, resume = CASES[lang][:3]
    text = copy if kind == "copy" else resume
    assert decide(_attempt(prompt, text), 0)[0] == "recover"


@pytest.mark.parametrize("lang", sorted(CASES))
@pytest.mark.parametrize("index", [3, 4, 5, 6],
                         ids=["past", "negation", "question", "conditional"])
def test_relato_negacao_pergunta_condicional_deliver(lang, index):
    case = CASES[lang]
    assert decide(_attempt(case[0], case[index]), 0)[0] == "deliver"


@pytest.mark.parametrize("lang", sorted(CASES))
def test_timeout_shell_localizado_incerto(lang):
    assert uncertain_timeout("bash", CASES[lang][7]) is True
