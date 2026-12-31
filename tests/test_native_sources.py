"""Testes sintéticos de NativeSources (sem rede nem conta)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from muse.web_input import NativeSources  # noqa: E402


class TestNativeSources(unittest.TestCase):
    def citations(self, sources):
        return sources.fields()["citations"]

    def test_presentation_citation_com_data_url(self):
        sources = NativeSources()
        sources.observe("delta.presentation", {
            "kind": "citation",
            "data": {"url": "https://example.com/artigo"},
        })

        self.assertEqual(sources.fields(), {
            "mode": "native",
            "retrieval_verified": False,
            "citations": [{
                "url": "https://example.com/artigo",
                "via": "presentation",
            }],
        })

    def test_resources_citation_com_uri(self):
        sources = NativeSources()
        sources.observe("delta.message_done", {
            "resources": [{
                "kind": "citation",
                "uri": "https://example.org/fonte",
            }],
        })

        self.assertEqual(self.citations(sources), [{
            "url": "https://example.org/fonte",
            "via": "resource",
        }])

    def test_dedup_entre_presentation_e_resources(self):
        sources = NativeSources()
        url = "https://example.com/mesma-fonte"
        sources.observe("delta.presentation", {
            "kind": "citation",
            "data": {"url": url},
        })
        sources.observe("delta.message_done", {
            "resources": [
                {"kind": "citation", "uri": url},
                {"kind": "citation", "uri": url},
                {"kind": "citation", "uri": "https://example.com/outra"},
            ],
        })

        self.assertEqual(self.citations(sources), [
            {"url": url, "via": "presentation"},
            {"url": "https://example.com/outra", "via": "resource"},
        ])

    def test_limite_de_oito_fontes(self):
        sources = NativeSources()
        resources = [
            {"kind": "citation", "uri": f"https://example.com/fonte-{i}"}
            for i in range(10)
        ]
        sources.observe("delta.message_done", {"resources": resources})

        citations = self.citations(sources)
        self.assertEqual(len(citations), 8)
        self.assertEqual(
            [item["url"] for item in citations],
            [f"https://example.com/fonte-{i}" for i in range(8)],
        )

    def test_ignora_url_com_query_string(self):
        sources = NativeSources()
        sources.observe("delta.presentation", {
            "kind": "citation",
            "data": {"url": "https://example.com/artigo?token=abc"},
        })
        sources.observe("delta.message_done", {
            "resources": [{
                "kind": "citation",
                "uri": "https://example.org/fonte?origem=apresentacao",
            }],
        })

        self.assertEqual(self.citations(sources), [])

    def test_ignora_url_com_credenciais(self):
        sources = NativeSources()
        for url in (
            "https://usuario@example.com/artigo",
            "https://usuario:senha@example.com/artigo",
            "https://:senha@example.com/artigo",
        ):
            with self.subTest(url=url):
                sources.observe("delta.presentation", {
                    "kind": "citation",
                    "data": {"url": url},
                })
        sources.observe("delta.message_done", {
            "resources": [{
                "kind": "citation",
                "uri": "https://usuario:senha@example.org/fonte",
            }],
        })

        self.assertEqual(self.citations(sources), [])

    def test_ignora_http(self):
        sources = NativeSources()
        sources.observe("delta.presentation", {
            "kind": "citation",
            "data": {"url": "http://example.com/artigo"},
        })
        sources.observe("delta.message_done", {
            "resources": [{
                "kind": "citation",
                "uri": "http://example.org/fonte",
            }],
        })

        self.assertEqual(self.citations(sources), [])

    def test_ignora_apresentacao_comum(self):
        sources = NativeSources()
        for payload in (
            {"kind": "image", "data": {"url": "https://example.com/foto"}},
            {"kind": "text", "data": {"url": "https://example.com/texto"}},
            {"data": {"url": "https://example.com/sem-kind"}},
        ):
            with self.subTest(payload=payload):
                sources.observe("delta.presentation", payload)

        self.assertEqual(self.citations(sources), [])

    def test_ignora_url_em_metadados_sem_indicacao_de_citacao(self):
        sources = NativeSources()
        sources.observe("delta.presentation", {
            "kind": "image",
            "data": {
                "metadata": {"url": "https://example.com/metadado"},
            },
        })
        sources.observe("delta.message_done", {
            "resources": [
                {
                    "kind": "image",
                    "metadata": {"url": "https://example.com/imagem"},
                },
                {
                    "metadata": {"uri": "https://example.com/sem-kind"},
                },
                {
                    "kind": "citation",
                    "metadata": {"url": "https://example.com/aninhada"},
                },
            ],
        })

        self.assertEqual(self.citations(sources), [])


if __name__ == "__main__":
    unittest.main()
