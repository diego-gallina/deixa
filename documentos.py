"""Extração de anexos e busca textual local, isolada por projeto."""
import csv
import io
import math
import os
import re
import sqlite3
import unicodedata
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

# Palavras sem valor de busca em perguntas e transcrições de reuniões.
_COMUNS = set("""
a ao aos as o os um uma umas uns e ou em de do das dos da num numa no na nos nas
pra para por que qual quais quanto quantos quanta quantas quem quando onde como se
pelo pela pelos pelas sobre com sem entre ate eu me meu minha meus minhas voce voces
ele ela eles elas esse essa esses essas este esta estes estas isso isto aqui la ser sao
foi era foram esta estao tem temos ter e sera pode podes poderia saber porfavor favor
diga fale falar disse algo arquivo anexo documento documentos reuniao reunioes preciso
chamada microfone gente agora ultimo ultima pergunta conseguiria consegue nosso nossa
""".split())


def _palavras(texto):
    texto = unicodedata.normalize("NFKD", texto.casefold())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return [t for t in re.findall(r"[^\W_]+", texto) if t not in _COMUNS]


@contextmanager
def _abrir():
    pasta = Path(os.environ.get("LOCALAPPDATA") or
                 os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "Deixa"
    pasta.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(pasta / "anexos.sqlite3", timeout=30)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript("""
            CREATE TABLE IF NOT EXISTS anexos (
                id INTEGER PRIMARY KEY, projeto TEXT NOT NULL, chave TEXT NOT NULL,
                nome TEXT NOT NULL, UNIQUE(projeto, chave)
            );
            CREATE TABLE IF NOT EXISTS trechos (
                id INTEGER PRIMARY KEY, anexo INTEGER NOT NULL REFERENCES anexos ON DELETE CASCADE,
                local TEXT NOT NULL, texto TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_trechos_anexo ON trechos(anexo);
            CREATE TABLE IF NOT EXISTS palavras (
                trecho INTEGER NOT NULL REFERENCES trechos ON DELETE CASCADE,
                termo TEXT NOT NULL, frequencia INTEGER NOT NULL, PRIMARY KEY(trecho, termo)
            );
            CREATE INDEX IF NOT EXISTS idx_palavras_termo ON palavras(termo, trecho);
        """)
        with con:
            yield con
    finally:
        con.close()


def _ler_texto(caminho):
    dados = caminho.read_bytes()
    if dados.startswith((b"\xff\xfe", b"\xfe\xff")):
        return dados.decode("utf-16")
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252")


def _linhas_tabela(valores, cabecalhos):
    campos = []
    for pos, valor in enumerate(valores):
        if valor is None or str(valor).strip() == "":
            continue
        nome = cabecalhos[pos] if pos < len(cabecalhos) else None
        campos.append(f"{nome}: {valor}" if nome else str(valor))
    return " | ".join(campos)


def _conteudo(caminho):
    formato = caminho.suffix.lower()
    if formato in {".txt", ".md"}:
        for n, linha in enumerate(_ler_texto(caminho).splitlines(), 1):
            yield f"linha {n}", linha
    elif formato == ".pdf":
        from pypdf import PdfReader
        pdf = PdfReader(str(caminho))
        for n, pagina in enumerate(pdf.pages, 1):
            yield f"p. {n}", pagina.extract_text() or ""
    elif formato == ".docx":
        from docx import Document
        doc = Document(caminho)
        for n, paragrafo in enumerate(doc.paragraphs, 1):
            yield f"parágrafo {n}", paragrafo.text
        for n, tabela in enumerate(doc.tables, 1):
            titulos = []
            for i, linha in enumerate(tabela.rows, 1):
                valores = [celula.text.strip() for celula in linha.cells]
                yield f"tabela {n}, linha {i}", _linhas_tabela(valores, titulos)
                if i == 1:
                    titulos = valores
    elif formato == ".xlsx":
        from openpyxl import load_workbook
        from openpyxl.utils import get_column_letter
        livro = load_workbook(caminho, read_only=True, data_only=True)
        try:
            for aba in livro.worksheets:
                titulos = None
                for i, valores in enumerate(aba.values, 1):
                    colunas = [p for p, v in enumerate(valores, 1) if v is not None and v != ""]
                    if not colunas:
                        continue
                    inicio = get_column_letter(colunas[0])
                    fim = get_column_letter(colunas[-1])
                    yield f"{aba.title}!{inicio}{i}:{fim}{i}", _linhas_tabela(valores, titulos or [])
                    if titulos is None:
                        titulos = [v if isinstance(v, str) else None for v in valores]
        finally:
            livro.close()
    elif formato == ".csv":
        texto = _ler_texto(caminho)
        try:
            dialeto = csv.Sniffer().sniff(texto[:8192], delimiters=",;\t")
        except csv.Error:
            dialeto = csv.excel
        titulos = []
        leitor = csv.reader(io.StringIO(texto, newline=""), dialeto)
        for n, valores in enumerate(leitor, 1):
            yield f"registro {n}", _linhas_tabela(valores, titulos)
            if n == 1:
                titulos = valores
    else:
        raise ValueError("Escolha um PDF, DOCX, XLSX, CSV, TXT ou MD.")


def _recortar(texto, tamanho=760):
    texto = " ".join(texto.split())
    while len(texto) > tamanho:
        corte = texto.rfind(" ", 0, tamanho + 1)
        corte = corte if corte > 0 else tamanho
        yield texto[:corte]
        texto = texto[corte:].lstrip()
    if texto:
        yield texto


def importar(projeto, caminho):
    """Por projeto, um novo arquivo com o mesmo nome substitui a edição anterior."""
    if not projeto:
        raise ValueError("Selecione um projeto para anexar o arquivo.")
    caminho = Path(caminho)
    total = 0
    with _abrir() as con:
        con.execute("DELETE FROM anexos WHERE projeto=? AND chave=?", (projeto, caminho.name.casefold()))
        anexo = con.execute("INSERT INTO anexos(projeto,chave,nome) VALUES(?,?,?)",
                            (projeto, caminho.name.casefold(), caminho.name)).lastrowid
        for local, conteudo in _conteudo(caminho):
            for texto in _recortar(conteudo):
                trecho = con.execute("INSERT INTO trechos(anexo,local,texto) VALUES(?,?,?)",
                                     (anexo, local, texto)).lastrowid
                termos = Counter(_palavras(texto))
                con.executemany("INSERT INTO palavras(trecho,termo,frequencia) VALUES(?,?,?)",
                                ((trecho, termo, vezes) for termo, vezes in termos.items()))
                total += 1
        if total == 0:
            raise ValueError("O arquivo não tem texto extraível. Para PDF escaneado, use uma cópia com OCR.")
    return total


def listar(projeto):
    with _abrir() as con:
        return [row[0] for row in con.execute("SELECT nome FROM anexos WHERE projeto=? ORDER BY chave", (projeto,))]


def remover(projeto, nome):
    with _abrir() as con:
        return bool(con.execute("DELETE FROM anexos WHERE projeto=? AND chave=?",
                                (projeto, nome.casefold())).rowcount)


def buscar(projeto, consulta, limite=4):
    """Classifica trechos do projeto por cobertura, raridade e frequência dos termos."""
    termos = list(dict.fromkeys(reversed(_palavras(consulta))))[:48]
    if not projeto or not termos or limite < 1:
        return []
    variaveis = ",".join("?" for _ in termos)
    with _abrir() as con:
        # Uma reimportação concorrente pode trocar todos os IDs dos trechos.
        con.execute("BEGIN")
        linhas = con.execute(f"""
            SELECT p.trecho, p.termo, p.frequencia
              FROM palavras p JOIN trechos t ON t.id=p.trecho JOIN anexos a ON a.id=t.anexo
             WHERE a.projeto=? AND p.termo IN ({variaveis})
        """, (projeto, *termos)).fetchall()
        if not linhas:
            return []
        contagem = Counter(termo for _, termo, _ in linhas)
        total = con.execute("""SELECT count(*) FROM trechos t JOIN anexos a ON a.id=t.anexo
                               WHERE a.projeto=?""", (projeto,)).fetchone()[0]
        notas = Counter()
        for trecho, termo, freq in linhas:
            notas[trecho] += math.log1p(total / contagem[termo]) * (1 + min(freq - 1, 3) * .1)
        ids = sorted(notas, key=lambda i: (-notas[i], i))[:limite]
        marcadores = ",".join("?" for _ in ids)
        resultados = con.execute(f"""
            SELECT t.id, a.nome, t.local, t.texto FROM trechos t JOIN anexos a ON a.id=t.anexo
            WHERE t.id IN ({marcadores})
        """, ids)
        por_id = {i: {"fonte": nome, "local": local, "texto": texto}
                  for i, nome, local, texto in resultados}
        return [por_id[i] for i in ids]
