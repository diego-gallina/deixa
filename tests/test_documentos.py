import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

import documentos


class Anexos(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        variavel = patch.dict(os.environ, {"LOCALAPPDATA": str(self.pasta)})
        variavel.start()
        self.addCleanup(variavel.stop)

    def test_projeto_persistente_reindexacao_e_exclusao(self):
        path = self.pasta / "cronograma.md"
        path.write_text("# Reunião\n\nEntrega do relatório na quinta-feira.", encoding="utf-8")
        self.assertEqual(documentos.importar("a", path), 2)
        documentos.importar("b", path)
        self.assertEqual(documentos.buscar("a", "Quando chega o relatorio?")[0],
                         {"fonte":"cronograma.md", "local":"linha 3", "texto":"Entrega do relatório na quinta-feira."})
        path.write_text("Nova entrega na segunda-feira.", encoding="utf-8")
        documentos.importar("a", path)
        self.assertEqual(documentos.buscar("a", "relatório"), [])
        self.assertEqual(len(documentos.buscar("b", "relatorio")), 1)
        self.assertTrue(documentos.remover("a", "Cronograma.MD"))
        self.assertFalse(documentos.remover("a", "Cronograma.MD"))
        self.assertEqual(documentos.listar("a"), [])
        self.assertEqual(documentos.listar("b"), ["cronograma.md"])
        self.assertTrue(path.is_file())

    def test_rollback_e_limites(self):
        path = self.pasta / "plano.txt"
        path.write_text("Bonificação " * 200, encoding="utf-8")
        quantidade = documentos.importar("a", path)
        self.assertGreater(quantidade, 1)
        path.write_text("  ")
        with self.assertRaises(ValueError):
            documentos.importar("a", path)
        trechos = documentos.buscar("a", "bonificação", limite=2)
        self.assertEqual(len(trechos), 2)
        self.assertTrue(all(len(item["texto"]) <= 760 for item in trechos))
        self.assertEqual(documentos.buscar("a", "que tem no documento?"), [])

    def test_docx_tabela_e_paragrafo(self):
        path = self.pasta / "contrato.docx"
        doc = Document()
        doc.add_paragraph("Contrato")
        doc.add_paragraph("Rescisão com aviso prévio.")
        tabela = doc.add_table(rows=2, cols=2)
        for i, valores in enumerate([["Plano","Reembolso"],["Essencial","R$ 50"]]):
            for j, valor in enumerate(valores):
                tabela.cell(i,j).text = valor
        doc.save(path)
        documentos.importar("a", path)
        self.assertEqual(documentos.buscar("a", "Rescisao")[0]["local"], "parágrafo 2")
        melhor = documentos.buscar("a", "reembolso essencial", 1)[0]
        self.assertEqual(melhor["local"], "tabela 1, linha 2")
        self.assertIn("R$ 50", melhor["texto"])

    def test_xlsx_e_csv(self):
        xlsx = self.pasta / "valores.xlsx"
        planilha = Workbook()
        aba = planilha.active
        aba.title = "Planos"
        aba.append(["Produto", "Preço"])
        aba.append(["Essencial", 190])
        planilha.save(xlsx)
        documentos.importar("a", xlsx)
        fonte = documentos.buscar("a", "preço essencial", 1)[0]
        self.assertEqual(fonte["local"], "Planos!A2:B2")
        self.assertIn("Preço: 190", fonte["texto"])
        csv = self.pasta / "clientes.csv"
        csv.write_bytes("Nome;Preço\nJosé;20\n".encode("cp1252"))
        documentos.importar("b", csv)
        self.assertEqual(documentos.buscar("b", "José", 1)[0]["local"], "registro 2")

    def test_pdf_com_texto_na_segunda_pagina(self):
        pdf = PdfWriter()
        pdf.add_blank_page(width=300, height=400)
        pagina = pdf.add_blank_page(width=300, height=400)
        fonte = DictionaryObject({NameObject("/Type"):NameObject("/Font"),
                                  NameObject("/Subtype"):NameObject("/Type1"),
                                  NameObject("/BaseFont"):NameObject("/Helvetica")})
        pagina[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): fonte})
        })
        fluxo = DecodedStreamObject()
        fluxo.set_data(b"BT /F1 12 Tf 10 100 Td (Entrega sexta-feira) Tj ET")
        pagina[NameObject("/Contents")] = pdf._add_object(fluxo)
        path = self.pasta / "memorando.pdf"
        pdf.write(path)
        documentos.importar("a", path)
        self.assertEqual(documentos.buscar("a", "entrega", 1)[0]["local"], "p. 2")


if __name__ == "__main__":
    unittest.main()
