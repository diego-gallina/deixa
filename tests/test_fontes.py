import json
import queue
import unittest
from unittest.mock import MagicMock, patch

import consulta


class FontesTest(unittest.TestCase):
    @patch("consulta.requests.post")
    def test_fala_progressiva_e_somente_citacoes_verificadas(self, post):
        resposta = post.return_value.__enter__.return_value
        resposta.status_code = 200
        fala = 'Custa "dez" reais amanhã.'
        refs = [{"id": "F1", "trecho": "dez reais"},
                {"id": "F2", "trecho": "cem reais"},
                {"id": "F42", "trecho": "dez reais"}]
        saida = json.dumps({"fala": fala, "referencias": refs}, ensure_ascii=True)
        eventos = queue.Queue()
        def pacotes(**kwargs):
            atual = ""
            for char in saida:
                yield json.dumps({"message": {"content": char}})
                while not eventos.empty():
                    tipo, trecho = eventos.get_nowait()
                    self.assertEqual(tipo, "trecho")
                    atual += trecho
                self.assertTrue(fala.startswith(atual))
            self.assertEqual(atual, fala)
            yield json.dumps({"done": True})
        resposta.iter_lines.side_effect = pacotes
        fontes = [{"titulo":"Página", "url":"https://example.org", "trecho":"Valor de dez reais."},
                  {"fonte":"Contrato", "texto":"Precisamos confirmar."}]
        consulta.consultar("Quanto custa?", [], eventos, fontes=fontes)
        tipo, citadas = eventos.get_nowait()
        self.assertEqual(tipo, "fontes_resposta")
        self.assertEqual(len(citadas), 1)
        self.assertEqual(citadas[0]["url"], fontes[0]["url"])
        self.assertEqual(citadas[0]["trecho"], "dez reais")
        self.assertEqual(eventos.get_nowait(), ("resposta_fim", ""))

    @patch("consulta.requests.post")
    def test_memoria_exige_evidencia_no_turno_original(self, post):
        historico = ["Chamada: A Ana vai enviar o relatório.", "Microfone: Obrigado."]
        item = {"tipo": "responsável", "texto": "Enviar relatório", "responsavel": "Ana",
                "turno": 1, "trecho":"A Ana vai enviar o relatório."}
        itens = [item, dict(item, turno=2), dict(item, trecho="prazo na sexta")]
        r = post.return_value.__enter__.return_value
        r.json.return_value = {"message": {"content": json.dumps({"itens": itens})}}
        self.assertEqual(consulta.propor_memoria(historico), [item])

    @patch("consulta.requests.post")
    def test_nunca_gera_memoria_para_historico_vazio(self, post):
        self.assertEqual(consulta.propor_memoria([]), [])
        post.assert_not_called()
