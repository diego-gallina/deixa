import json
import queue
import unittest
from unittest.mock import MagicMock, patch

import consulta


class ConsultaTest(unittest.TestCase):
    def test_preserva_ordem_e_recupera_assunto(self):
        negociacao = ["Chamada: Qual é o prazo da proposta?", "Microfone: Quinta de manhã."]
        conversa = negociacao + [f"Microfone: Outro assunto. {'a' * 150}" for _ in range(60)]
        dados = consulta.selecionar_contexto("Quando envio a proposta?", conversa)
        self.assertEqual(dados["trechos_anteriores"][:2], negociacao)
        self.assertEqual(dados["conversa_recente"][-1], conversa[-1])

    def test_pedido_padrao_busca_ultima_chamada_sem_perder_ressalva(self):
        decisao = "Microfone: " + "Detalhamos o processo. " * 20 + "Mas o jurídico ainda não aprovou."
        chave = ["Chamada: Como está o contrato?", decisao]
        conversa = chave + ["Microfone: Acho que sim. " + "x" * 180] * 45
        conversa += ["Chamada: Pode explicar o contrato?", "Microfone: Um momento."]
        for pedido in ["", consulta.PEDIDO_PADRAO]:
            with self.subTest(pedido=pedido):
                dados = consulta.selecionar_contexto(pedido, conversa)
                self.assertEqual(dados["trechos_anteriores"], chave)

    def test_nao_corta_ressalva_em_turno_acima_do_orcamento(self):
        conversa = ["Chamada: Qual é o prazo de renovação?",
                    "Microfone: Renove. " * 160 + "Só se houver aprovação."]
        conversa += ["Chamada: Troca de assunto. " + "x" * 160] * 40
        dados = consulta.selecionar_contexto("Qual o prazo de renovação?", conversa)
        self.assertEqual(dados["trechos_anteriores"], [])

    @patch("consulta.requests.post")
    def test_rotulo_fragmentado_nao_aparece_na_fala(self, post):
        fila = queue.Queue()
        resposta = MagicMock(status_code=200)
        post.return_value.__enter__.return_value = resposta
        resposta.iter_lines.return_value = [
            json.dumps({"message": {"content": parte}, "done": final})
            for parte, final in [("Micro", False), ("fone:", False), (" Eu", False), (" envio.", True)]
        ]
        consulta.consultar("", ["Chamada: Quem envia?"], fila)
        self.assertEqual(list(fila.queue), [("trecho", "Eu"), ("trecho", " envio."), ("resposta_fim", "")])

    @patch("consulta.requests.post")
    def test_stream_preserva_espacos_e_ignora_raciocinio(self, post):
        fila = queue.Queue()
        resposta = MagicMock(status_code=200)
        post.return_value.__enter__.return_value = resposta

        def linhas(**kwargs):
            yield json.dumps({"message": {"thinking": "interno"}, "done": False})
            yield json.dumps({"message": {"content": "Confirmo"}, "done": False})
            self.assertEqual(fila.get_nowait(), ("trecho", "Confirmo"))
            yield json.dumps({"message": {"content": " amanhã."}, "done": True})

        resposta.iter_lines.side_effect = linhas
        consulta.consultar("", ["Chamada: Quando você confirma?"], fila)
        self.assertEqual(list(fila.queue), [("trecho", " amanhã."), ("resposta_fim", "")])
        self.assertFalse(post.call_args.kwargs["json"]["think"])

    @patch("consulta.requests.post")
    def test_stream_interrompido_e_retentavel(self, post):
        fila = queue.Queue()
        post.return_value.__enter__.return_value.iter_lines.return_value = []
        consulta.consultar("", [], fila)
        self.assertEqual(fila.get_nowait()[0], "erro_resposta")
