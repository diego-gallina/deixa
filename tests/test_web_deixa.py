from unittest import TestCase
from unittest.mock import patch

import requests

import web_deixa as web


def rss(items):
    return ("<rss><channel>" + "".join(
        f"<item><title>{t}</title><link>{u}</link><description>{d}</description></item>"
        for t, u, d in items) + "</channel></rss>").encode()


class BuscaWeb(TestCase):
    def test_envia_apenas_termos_e_retorna_trecho_sem_html(self):
        resultado = rss([("Fonte", "https://site.br/artigo", "Texto &lt;b&gt;pesquisado&lt;/b&gt;")])
        with patch.object(web, "_baixar", return_value=resultado) as obter:
            fontes = web.buscar("  termos confirmados  ")
        obter.assert_called_once_with(web.BING, {"format": "rss", "q": "termos confirmados"})
        self.assertEqual(fontes, [{"titulo":"Fonte", "trecho":"Texto pesquisado", "url":"https://site.br/artigo"}])

    def test_remove_links_duplicados_inseguros_e_limita_fontes(self):
        itens = [("x", link, "amostra") for link in ("javascript:alert(1)", "http://a.br", "http://a.br",
                 "https://user@b.br", "http://[", "https://bad\\ok") + tuple(f"https://a.br/{i}" for i in range(9))]
        with patch.object(web, "_baixar", return_value=rss(itens)):
            fontes = web.buscar("termos")
        self.assertEqual([r["url"] for r in fontes], ["http://a.br", "https://a.br/0", "https://a.br/1", "https://a.br/2"])

    def test_fallback_mesma_consulta_e_link_publicado(self):
        html = b'<div data-type="web"><a href="/go/v1/id"><div class="title">Titulo</div></a><div class="generic-snippet"><div class="content">Trecho</div></div></div>'
        with patch.object(web, "_baixar", side_effect=[requests.Timeout(), html]) as obter:
            fontes = web.buscar("abc")
        self.assertEqual(obter.call_args.args, (web.BRAVE, {"q": "abc"}))
        self.assertEqual(fontes[0]["url"], "https://search.brave.com/go/v1/id")

    def test_vazio_offline_e_entrada_invalida(self):
        with patch.object(web, "_baixar", side_effect=[rss([]), b"<html></html>"]):
            self.assertEqual(web.buscar("abc"), [])
        with patch.object(web, "_baixar", side_effect=requests.ConnectionError()):
            with self.assertRaises(RuntimeError):
                web.buscar("abc")
        with patch.object(web, "_baixar") as baixar:
            for consulta in (" ", None, {"reuniao":"segredo"}, "q"*501):
                with self.assertRaises(ValueError):
                    web.buscar(consulta)
            baixar.assert_not_called()
