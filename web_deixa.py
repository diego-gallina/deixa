"""Busca opcional. A única entrada é a consulta revisada pela pessoa no painel."""
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup


BING = "https://www.bing.com/search"
BRAVE = "https://search.brave.com/search"
LIMITE = 4
MAX_BYTES = 2_000_000


def _baixar(url, parametros):
    # Uma requisição isolada por provedor, sem sessão persistente nem páginas de destino.
    with requests.get(url, params=parametros, allow_redirects=False, stream=True,
                      timeout=(3.5, 7)) as resposta:
        resposta.raise_for_status()
        if resposta.status_code != 200:
            raise ValueError("O buscador não disponibilizou os resultados.")
        dados = bytearray()
        for parte in resposta.iter_content(32768):
            dados.extend(parte)
            if len(dados) > MAX_BYTES:
                raise ValueError("Resposta do buscador muito grande.")
        return bytes(dados)


def _limpar(texto):
    return " ".join(texto.split())


def _resultados(registros):
    lista = []
    links = set()
    for titulo, trecho, link in registros:
        titulo, trecho, link = _limpar(titulo), _limpar(trecho), link.strip()
        if not titulo or not trecho or not link or link in links:
            continue
        try:
            url = urlsplit(link)
            if url.scheme not in ("https", "http") or not url.hostname or url.username is not None:
                continue
        except ValueError:
            continue
        if any(char.isspace() or ord(char) < 32 or char == "\\" for char in link):
            continue
        lista.append({"titulo": titulo[:220], "trecho": trecho[:700], "url": link})
        links.add(link)
        if len(lista) == LIMITE:
            break
    return lista


def _bing(consulta):
    dados = _baixar(BING, {"format": "rss", "q": consulta})
    raiz = ElementTree.fromstring(dados)
    if raiz.tag != "rss":
        raise ValueError("Formato de busca inesperado.")
    return _resultados((item.findtext("title", ""),
                        BeautifulSoup(item.findtext("description", ""), "html.parser").get_text(" ", strip=True),
                        item.findtext("link", "")) for item in raiz.findall("./channel/item"))


def _brave(consulta):
    pagina = BeautifulSoup(_baixar(BRAVE, {"q": consulta}), "html.parser")
    registros = []
    for item in pagina.select('[data-type="web"]'):
        titulo = item.select_one(".title")
        texto = item.select_one(".generic-snippet .content, .snippet-description")
        link = titulo.find_parent("a", href=True) if titulo else None
        if not texto or not link:
            continue
        destino = link["href"]
        # Em algumas regiões o resultado publicado é um link intermediário do Brave.
        if destino.startswith("/go/"):
            destino = urljoin(BRAVE, destino)
        registros.append((titulo.get_text(" ", strip=True), texto.get_text(" ", strip=True), destino))
    return _resultados(registros)


def buscar(consulta_confirmada):
    """Retorna até quatro fontes. Não aceita transcrição, projeto ou objetos de sessão."""
    if not isinstance(consulta_confirmada, str) or not 1 <= len(consulta_confirmada.strip()) <= 500:
        raise ValueError("Escreva uma pesquisa de até 500 caracteres.")
    consulta = consulta_confirmada.strip()
    falhas = 0
    for provedor in (_bing, _brave):
        try:
            fontes = provedor(consulta)
        except (requests.RequestException, ValueError, ElementTree.ParseError):
            falhas += 1
            continue
        if fontes:
            return fontes
    if falhas == 2:
        raise RuntimeError("Os buscadores estão indisponíveis. Tente novamente em instantes.")
    return []
