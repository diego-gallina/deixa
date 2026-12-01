"""Memória local de itens revisados. O áudio e a transcrição completa ficam fora do banco."""
import hashlib
import json
import os
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Projeto:
    id: int
    nome: str


@dataclass(frozen=True)
class Item:
    id: int
    projeto_id: int
    reuniao_id: int
    tipo: str
    texto: str
    trecho: str
    substitui_id: int | None
    criado_em: str
    titulo_reuniao: str


def _texto(valor, campo):
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError(f"Preencha o campo {campo}.")
    return valor.strip()


def _item(tipo, texto, trecho, substitui_id=None):
    chave = unicodedata.normalize("NFKD", _texto(tipo, "tipo").casefold())
    chave = "".join(c for c in chave if not unicodedata.combining(c))
    tipos = {"decisao": "decisão", "decisoes": "decisão", "responsavel": "responsável",
             "responsaveis": "responsável", "pendencia": "pendência", "pendencias": "pendência"}
    if chave not in tipos:
        raise ValueError("Escolha decisão, responsável ou pendência.")
    if substitui_id is not None and (type(substitui_id) is not int or substitui_id <= 0):
        raise ValueError("Escolha um item válido para substituir.")
    return tipos[chave], _texto(texto, "texto"), _texto(trecho, "trecho de origem"), substitui_id


_COMUNS = set("""
a o as os um uma uns umas e ou de do da dos das no na nos nas em sobre para pra por
que qual quais quem quando como quanto quantas quantos quanta me meu minha eu voce a gente
foi ficou ficaram ficam fica fomos era sao e ta tem temos teve ser estar esta estao estava
ja ainda tambem favor pode poderia preciso dizer diz diga lembrar lembra lembre mesmo
projeto projetos reuniao reunioes conversa conversas ultima ultimas ultimo ultimos
ele ela eles elas com ao aos essa esse isso aquilo hoje ate certa certo pelo pela pelos pelas
saber nosso nossa nossos nossas se houve ficou afinal anteriormente
""".split())
_CATEGORIAS = {
    "decisão": {"decisao", "decisoes", "decidido", "decidida", "decidimos", "decidiu",
                "combinado", "combinados", "combinamos", "acordo", "acordos"},
    "pendência": {"pendencia", "pendencias", "pendente", "pendentes", "falta", "faltou", "faltam",
                  "aberto", "aberta", "abertos", "abertas", "pendurou"},
    "responsável": {"responsavel", "responsaveis", "encarregado", "encarregada", "quem"},
}
_GERAIS = {"resumo", "historico", "contexto", "memoria", "atualizacao", "panorama"}


def _palavras(texto):
    norm = unicodedata.normalize("NFKD", texto.casefold())
    return set(re.findall(r"[a-z0-9]+", "".join(c for c in norm if not unicodedata.combining(c))))


def _topicos(palavras):
    # Aproxima plurais frequentes preservando nomes, números e siglas curtas.
    return {p.removesuffix("s") if len(p) > 4 else p for p in palavras if p not in _COMUNS}


_ESQUEMA = """
CREATE TABLE IF NOT EXISTS projetos (
 id INTEGER PRIMARY KEY, nome TEXT NOT NULL, chave_nome TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS vocabularios (
 projeto_id INTEGER PRIMARY KEY REFERENCES projetos(id) ON DELETE CASCADE,
 termos TEXT NOT NULL CHECK(length(termos) BETWEEN 1 AND 180)
);
CREATE TABLE IF NOT EXISTS reunioes (
 id INTEGER PRIMARY KEY, projeto_id INTEGER NOT NULL REFERENCES projetos(id), titulo TEXT NOT NULL,
 chave_revisao TEXT, conteudo_hash TEXT,
 UNIQUE (id, projeto_id), UNIQUE (projeto_id, chave_revisao)
);
CREATE TABLE IF NOT EXISTS itens (
 id INTEGER PRIMARY KEY,
 projeto_id INTEGER NOT NULL REFERENCES projetos(id),
 reuniao_id INTEGER NOT NULL,
 tipo TEXT NOT NULL CHECK (tipo IN ('decisão','responsável','pendência')),
 texto TEXT NOT NULL, trecho TEXT NOT NULL,
 substitui_id INTEGER UNIQUE,
 criado_em TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 UNIQUE (id, projeto_id),
 FOREIGN KEY (reuniao_id, projeto_id) REFERENCES reunioes(id, projeto_id),
 FOREIGN KEY (substitui_id, projeto_id) REFERENCES itens(id, projeto_id)
);
CREATE INDEX IF NOT EXISTS itens_por_projeto ON itens(projeto_id,id);
"""
_LER_ITEM = """
 SELECT i.id,i.projeto_id,i.reuniao_id,i.tipo,i.texto,i.trecho,i.substitui_id,
        i.criado_em,r.titulo AS titulo_reuniao
 FROM itens i JOIN reunioes r ON r.id=i.reuniao_id
"""


class Memoria:
    def __init__(self, caminho=None):
        if caminho is None:
            base = os.getenv("LOCALAPPDATA") or os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share"
            caminho = Path(base) / "Deixa" / "memoria.sqlite3"
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        with self._conexao() as banco:
            banco.executescript(_ESQUEMA)

    @contextmanager
    def _conexao(self, escrita=False):
        banco = sqlite3.connect(self.caminho, timeout=10)
        try:
            banco.row_factory = sqlite3.Row
            banco.execute("PRAGMA foreign_keys=ON")
            if escrita:
                banco.execute("BEGIN IMMEDIATE")
            yield banco
            banco.commit()
        except BaseException:
            banco.rollback()
            raise
        finally:
            banco.close()

    def projetos(self):
        with self._conexao() as banco:
            return [Projeto(**r) for r in banco.execute("SELECT id,nome FROM projetos ORDER BY chave_nome")]

    def criar_projeto(self, nome):
        nome = _texto(nome, "nome do projeto")
        chave = unicodedata.normalize("NFKC", nome).casefold()
        with self._conexao(escrita=True) as banco:
            banco.execute("INSERT INTO projetos(nome,chave_nome) VALUES(?,?) ON CONFLICT(chave_nome) DO NOTHING",
                          (nome, chave))
            linha = banco.execute("SELECT id,nome FROM projetos WHERE chave_nome=?", (chave,)).fetchone()
            return Projeto(**linha)

    def vocabulario(self, projeto_id):
        with self._conexao() as banco:
            linha = banco.execute("SELECT termos FROM vocabularios WHERE projeto_id=?", (projeto_id,)).fetchone()
            return linha["termos"] if linha else ""

    def salvar_vocabulario(self, projeto_id, termos):
        termos = termos.strip()
        if len(termos) > 180:
            raise ValueError("Use até 180 caracteres para os nomes e siglas.")
        with self._conexao(escrita=True) as banco:
            if termos:
                banco.execute("INSERT INTO vocabularios(projeto_id, termos) VALUES(?, ?) "
                              "ON CONFLICT(projeto_id) DO UPDATE SET termos=excluded.termos", (projeto_id, termos))
            else:
                banco.execute("DELETE FROM vocabularios WHERE projeto_id=?", (projeto_id,))

    def iniciar_reuniao(self, projeto_id, titulo=""):
        titulo = titulo.strip() or "Reunião"
        with self._conexao(escrita=True) as banco:
            return banco.execute("INSERT INTO reunioes(projeto_id,titulo) VALUES(?,?)",
                                 (projeto_id, titulo)).lastrowid

    @staticmethod
    def _inserir(banco, projeto_id, reuniao_id, item):
        anterior = item[3]
        if anterior is not None:
            ativo = banco.execute(
                "SELECT 1 FROM itens i WHERE i.projeto_id=? AND i.id=? "
                "AND NOT EXISTS (SELECT 1 FROM itens n WHERE n.substitui_id=i.id)",
                (projeto_id, anterior)).fetchone()
            if ativo is None:
                raise ValueError("O item escolhido para substituir já mudou ou pertence a outro projeto.")
        return banco.execute(
            "INSERT INTO itens(projeto_id,reuniao_id,tipo,texto,trecho,substitui_id) VALUES(?,?,?,?,?,?)",
            (projeto_id, reuniao_id, *item)).lastrowid

    def salvar_item(self, projeto_id, reuniao_id, tipo, texto, trecho, substitui_id=None):
        item = _item(tipo, texto, trecho, substitui_id)
        with self._conexao(escrita=True) as banco:
            novo = self._inserir(banco, projeto_id, reuniao_id, item)
            return Item(**banco.execute(_LER_ITEM + " WHERE i.id=?", (novo,)).fetchone())

    def salvar_revisao(self, projeto_id, titulo, itens, *, chave=None):
        """Confirma todos os itens de uma reunião juntos. Reutilize a chave ao repetir o pedido."""
        titulo = _texto(titulo, "título da reunião")
        valores = [_item(i.get("tipo"), i.get("texto"), i.get("trecho"), i.get("substitui_id")) for i in itens]
        if not valores:
            raise ValueError("Selecione pelo menos um item para salvar.")
        dados = json.dumps([titulo, valores], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        assinatura = hashlib.sha256(dados).hexdigest()
        chave = "conteudo:" + assinatura if chave is None else _texto(chave, "chave da revisão")
        with self._conexao(escrita=True) as banco:
            anterior = banco.execute("SELECT id,conteudo_hash FROM reunioes WHERE projeto_id=? AND chave_revisao=?",
                                     (projeto_id, chave)).fetchone()
            if anterior is not None:
                if anterior["conteudo_hash"] != assinatura:
                    raise ValueError("Esta revisão já foi salva com outro conteúdo.")
                return anterior["id"]
            reuniao_id = banco.execute(
                "INSERT INTO reunioes(projeto_id,titulo,chave_revisao,conteudo_hash) VALUES(?,?,?,?)",
                (projeto_id, titulo, chave, assinatura)).lastrowid
            for item in valores:
                self._inserir(banco, projeto_id, reuniao_id, item)
            return reuniao_id

    def itens(self, projeto_id):
        with self._conexao() as banco:
            return [Item(**r) for r in banco.execute(
                _LER_ITEM + " WHERE i.projeto_id=? AND NOT EXISTS "
                "(SELECT 1 FROM itens n WHERE n.substitui_id=i.id) ORDER BY i.id DESC", (projeto_id,))]

    def buscar(self, projeto_id, pergunta, limite=4):
        """Pesquisa determinística entre itens ativos do projeto, sem chamar o modelo."""
        if limite <= 0:
            return []
        itens = self.itens(projeto_id)
        palavras = _palavras(pergunta)
        categorias = {k for k, termos in _CATEGORIAS.items() if palavras & termos}
        termos = _topicos(palavras.difference(_GERAIS, *_CATEGORIAS.values()))
        if not termos:
            if categorias:
                return [item for item in itens if item.tipo in categorias][:limite]
            return itens[:limite] if palavras & _GERAIS else []

        candidatos = []
        for item in itens:
            texto = _topicos(_palavras(item.texto))
            origem = _topicos(_palavras(item.trecho + " " + item.titulo_reuniao))
            acertos = termos & (texto | origem)
            if acertos:
                relevancia = (len(acertos), item.tipo in categorias, len(termos & texto), item.id)
                candidatos.append((relevancia, item))
        candidatos.sort(key=lambda par: par[0], reverse=True)
        return [item for _, item in candidatos[:limite]]

    def contexto(self, projeto_id, limite=4000):
        linhas = []
        restante = max(0, limite)
        for item in self.itens(projeto_id):
            linha = f"{item.tipo} · {item.texto[:500]} (reunião: {item.titulo_reuniao[:100]}; trecho: {item.trecho[:300]})"
            if len(linha) > restante:
                break
            linhas.append(linha)
            restante -= len(linha) + 1
        return "\n".join(linhas)
