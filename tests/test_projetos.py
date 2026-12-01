import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from projetos import Memoria


class TesteMemoria(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.arquivo = Path(pasta.name) / "dados" / "teste.db"
        self.m = Memoria(self.arquivo)
        self.p = self.m.criar_projeto("Ponte").id
        self.item = dict(tipo="decisão", texto="Publicar na sexta", trecho="Fechado, sexta vamos publicar.")

    def test_persistencia_e_isolamento_de_projetos(self):
        p2 = self.m.criar_projeto("Outro").id
        self.m.salvar_revisao(self.p, "Planejamento", [self.item])
        outra = Memoria(self.arquivo)
        self.assertEqual(outra.criar_projeto(" PONTE ").id, self.p)
        self.assertEqual([p.nome for p in outra.projetos()], ["Outro", "Ponte"])
        self.assertEqual(outra.itens(p2), [])
        self.assertEqual(outra.contexto(p2), "")
        item = outra.itens(self.p)[0]
        self.assertEqual(item.trecho, self.item["trecho"])
        self.assertEqual(item.titulo_reuniao, "Planejamento")
        self.assertIn(self.item["texto"], outra.contexto(self.p))

    def test_revisao_simultanea_idempotente_e_conflito_de_conteudo(self):
        def salvar(_):
            return self.m.salvar_revisao(self.p, "Alinhamento", [self.item], chave="mesma-reuniao")
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(salvar, range(8)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(len(self.m.itens(self.p)), 1)
        with self.assertRaises(ValueError):
            self.m.salvar_revisao(self.p, "Outro título", [self.item], chave="mesma-reuniao")

    def test_correcao_com_fonte_e_rollback_de_lote(self):
        self.m.salvar_revisao(self.p, "Plano", [self.item])
        anterior = self.m.itens(self.p)[0]
        correcao = dict(tipo="decisão", texto="Publicar na segunda", trecho="Mudou para segunda.",
                        substitui_id=anterior.id)
        self.m.salvar_revisao(self.p, "Ajuste", [correcao], chave="ajuste")
        # O retry deve encontrar a reunião antes de validar a versão anterior já substituída.
        self.m.salvar_revisao(self.p, "Ajuste", [correcao], chave="ajuste")
        with self.assertRaises(ValueError):
            self.m.salvar_revisao(self.p, "Inválida", [self.item, correcao])
        novo, = self.m.itens(self.p)
        self.assertEqual(novo.substitui_id, anterior.id)
        self.assertEqual(novo.titulo_reuniao, "Ajuste")
        self.assertNotIn(self.item["texto"], self.m.contexto(self.p))
        with sqlite3.connect(self.arquivo) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM reunioes").fetchone()[0], 2)
            self.assertEqual(c.execute("SELECT trecho FROM itens WHERE id=?", (anterior.id,)).fetchone()[0],
                             self.item["trecho"])

    def test_recusa_correcao_de_outro_projeto_ou_trecho_ausente(self):
        self.m.salvar_revisao(self.p, "Plano", [self.item])
        p2 = self.m.criar_projeto("Outro").id
        with self.assertRaises(ValueError):
            self.m.salvar_revisao(p2, "Outro", [dict(self.item, substitui_id=self.m.itens(self.p)[0].id)])
        with self.assertRaises(ValueError):
            self.m.salvar_revisao(p2, "Sem origem", [dict(self.item, trecho=" ")])
        self.assertEqual(self.m.itens(p2), [])

    def test_salvar_item_verifica_a_reuniao_de_origem(self):
        r = self.m.iniciar_reuniao(self.p)
        p2 = self.m.criar_projeto("Outro").id
        with self.assertRaises(sqlite3.IntegrityError):
            self.m.salvar_item(p2, r, **self.item)
        item = self.m.salvar_item(self.p, r, "Responsáveis", "Ana envia o painel", "Eu envio o painel.")
        self.assertEqual(item.tipo, "responsável")

    def test_busca_por_topico_ou_tipo_com_origem_e_escopo(self):
        items = [dict(tipo="responsável", texto="Ana atualiza o painel", trecho="Ana cuida do painel."),
                 dict(tipo="pendência", texto="Confirmar orçamento", trecho="Quanto ainda falta confirmar?")]
        self.m.salvar_revisao(self.p, "Alinhamento", items)
        p2 = self.m.criar_projeto("Outro").id
        self.m.salvar_revisao(p2, "Outro", [dict(items[0], texto="Outra pessoa atualiza o painel")])
        self.assertEqual(self.m.buscar(self.p,"Quem ficou responsável pelo painel?")[0].texto, items[0]["texto"])
        self.assertEqual([r.tipo for r in self.m.buscar(self.p,"O que ficou pendente?")], ["pendência"])
        self.assertEqual(self.m.buscar(self.p,"Como está a cotação do euro?"), [])
        self.assertEqual(len(self.m.buscar(self.p,"resumo do projeto", limite=1)), 1)

    def test_vocabulario_persiste_por_projeto_e_pode_ser_apagado(self):
        outro = self.m.criar_projeto("Outro").id
        self.assertEqual(self.m.vocabulario(self.p), "")
        self.m.salvar_vocabulario(self.p, "Nome antigo")
        self.m.salvar_vocabulario(self.p, " Rê, WEG ")
        self.m.salvar_vocabulario(outro, "SAP")
        reaberta = Memoria(self.arquivo)
        self.assertEqual(reaberta.vocabulario(self.p), "Rê, WEG")
        self.assertEqual(reaberta.vocabulario(outro), "SAP")
        with self.assertRaises(ValueError):
            reaberta.salvar_vocabulario(self.p, "Z" * 181)
        self.assertEqual(reaberta.vocabulario(self.p), "Rê, WEG")
        reaberta.salvar_vocabulario(self.p, " ")
        novamente = Memoria(self.arquivo)
        self.assertEqual(novamente.vocabulario(self.p), "")
        self.assertEqual(novamente.vocabulario(outro), "SAP")
