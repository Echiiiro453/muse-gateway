"""Testes sintéticos estendidos de muse.web_input (sem rede)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muse.web_input import page_text, source_url  # noqa: E402


def html_response(body, head="", content_type="text/html; charset=utf-8"):
    doc = f"<html><head>{head}</head><body>{body}</body></html>"
    return (200, {"content-type": content_type}, doc.encode("utf-8"))


class TestSourceUrl(unittest.TestCase):
    def test_https_valida(self):
        self.assertTrue(source_url("https://example.com/artigo"))
        self.assertTrue(source_url("https://sub.example.com.br/a/b?x=1&y=2"))
        self.assertTrue(source_url("https://example.com:443/artigo"))

    def test_rejeita_userinfo(self):
        for url in ("https://user@example.com/artigo",
                    "https://user:senha@example.com/artigo",
                    "https://:senha@example.com/artigo",
                    "https://example.com@evil.example/artigo"):
            with self.subTest(url=url):
                self.assertFalse(source_url(url))

    def test_rejeita_espacos(self):
        for url in ("https://example.com/a b",
                    " https://example.com/artigo",
                    "https://example.com/artigo ",
                    "https://exa mple.com/artigo",
                    "https://example.com/a\tb",
                    "https://example.com/a\nb"):
            with self.subTest(url=url):
                self.assertFalse(source_url(url))

    def test_rejeita_portas_nao_443(self):
        for url in ("https://example.com:80/artigo",
                    "https://example.com:8443/artigo",
                    "https://example.com:0/artigo",
                    "https://example.com:4430/artigo"):
            with self.subTest(url=url):
                self.assertFalse(source_url(url))

    def test_rejeita_caminhos_relativos(self):
        for url in ("/artigo", "artigo", "./artigo", "../artigo",
                    "//example.com/artigo", "example.com/artigo",
                    "?busca=teste", "#secao", "", "   "):
            with self.subTest(url=url):
                self.assertFalse(source_url(url))


class TestPageTextHtml(unittest.TestCase):
    def test_remove_script_style_template_noscript(self):
        text = page_text(html_response(
            "<p>Texto visível</p>"
            "<script>var segredo = 'script-nao';</script>"
            "<style>.x { content: 'style-nao'; }</style>"
            "<template><p>template-nao</p></template>"
            "<noscript><p>noscript-nao</p></noscript>"
            "<p>Depois</p>"))
        self.assertIn("Texto visível", text)
        self.assertIn("Depois", text)
        for proibido in ("script-nao", "style-nao", "template-nao",
                         "noscript-nao"):
            self.assertNotIn(proibido, text)

    def test_preserva_texto_util_e_entidades(self):
        text = page_text(html_response(
            "<article><p>Peixe &amp; salada por R$ 25,00.</p>"
            "<p>Texto com <strong>ênfase</strong> e "
            "<a href='https://example.com'>link útil</a>.</p></article>"))
        self.assertIn("Peixe & salada por R$ 25,00.", text)
        self.assertIn("ênfase", text)
        self.assertIn("link útil", text)

    def test_separa_titulos_e_paragrafos(self):
        text = page_text(html_response(
            "<h1>Título principal</h1><p>Primeiro parágrafo.</p>"
            "<h2>Subtítulo</h2><p>Segundo parágrafo.</p>"
            "<p>Terceiro parágrafo.</p>"))
        self.assertRegex(text, r"Título principal\s*\n+\s*Primeiro parágrafo\.")
        self.assertRegex(text, r"Primeiro parágrafo\.\s*\n+\s*Subtítulo")
        self.assertRegex(text, r"Segundo parágrafo\.\s*\n+\s*Terceiro parágrafo\.")

    def test_nao_entrega_markup(self):
        text = page_text(html_response(
            "<div class='conteudo' data-x='1'><p id='p1'>Só o texto</p>"
            "<span style='color:red'>aqui</span></div>"))
        self.assertIn("Só o texto", text)
        self.assertIn("aqui", text)
        for markup in ("<div", "<p", "</p>", "<span", "class=",
                       "data-x", "style="):
            self.assertNotIn(markup, text)

    def test_head_so_entrega_title(self):
        text = page_text(html_response(
            "<p>Corpo da página</p>",
            head=("<title>Título da aba</title>"
                  "<meta name='description' content='meta-nao'>"
                  "<meta property='og:title' content='og-nao'>"
                  "<link rel='stylesheet' href='estilo.css'>"
                  "texto-solto-no-head")))
        self.assertIn("Título da aba", text)
        self.assertIn("Corpo da página", text)
        for proibido in ("meta-nao", "og-nao", "estilo.css",
                         "texto-solto-no-head"):
            self.assertNotIn(proibido, text)

    def test_title_separado_do_corpo(self):
        text = page_text(html_response(
            "<p>Começo do corpo</p>", head="<title>Título da aba</title>"))
        self.assertRegex(text, r"Título da aba\s*\n+\s*Começo do corpo")

    def test_remove_conteudo_hidden(self):
        text = page_text(html_response(
            "<p>Visível um</p>"
            "<p hidden>hidden-nao</p>"
            "<div hidden=''><p>filho-hidden-nao</p></div>"
            "<p hidden='hidden'>hidden-valor-nao</p>"
            "<p aria-hidden='true'>aria-hidden-nao</p>"
            "<p style='display:none'>display-none-nao</p>"
            "<p style='visibility: hidden'>visibility-nao</p>"
            "<input type='hidden' value='input-hidden-nao'>"
            "<p>Visível dois</p>"))
        self.assertIn("Visível um", text)
        self.assertIn("Visível dois", text)
        for proibido in ("hidden-nao", "filho-hidden-nao",
                         "hidden-valor-nao", "aria-hidden-nao",
                         "display-none-nao", "visibility-nao",
                         "input-hidden-nao"):
            self.assertNotIn(proibido, text)


class TestPageTextPlainEJson(unittest.TestCase):
    def test_preserva_texto_plain(self):
        raw = "Linha um\nLinha dois com acentuação.\n\nFim."
        text = page_text((200, {"content-type": "text/plain; charset=utf-8"},
                          raw.encode("utf-8")))
        self.assertEqual(text, raw)

    def test_preserva_texto_json(self):
        raw = '{"titulo": "Acentuação", "itens": [1, 2], "ok": true}'
        text = page_text((200, {"content-type": "application/json"},
                          raw.encode("utf-8")))
        self.assertEqual(text, raw)

    def test_json_com_markup_preservado_como_texto(self):
        raw = '{"html": "<p>não é página</p>"}'
        text = page_text((200, {"content-type": "application/json; charset=utf-8"},
                          raw.encode("utf-8")))
        self.assertEqual(text, raw)


if __name__ == "__main__":
    unittest.main()
