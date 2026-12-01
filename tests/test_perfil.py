import queue
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from captura import carregar_modelo


class TestePerfilTranscricao(unittest.TestCase):
    def setUp(self):
        self.carregar = Mock()
        modulo = SimpleNamespace(WhisperModel=self.carregar)
        self.enterContext(patch.dict("sys.modules", {"faster_whisper": modulo}))
        self.eventos = queue.Queue()

    def test_precisa_carrega_turbo_e_informa_download(self):
        modelo, nome = carregar_modelo("precisa", self.eventos)
        self.assertIs(modelo, self.carregar.return_value)
        self.assertIn("Turbo", nome)
        self.assertIn("1,6 GB", self.eventos.get_nowait()[1])
        self.carregar.assert_called_once_with("large-v3-turbo", device="cpu", compute_type="int8")

    def test_falha_no_turbo_reaproveita_small_instalado(self):
        instalado = object()
        self.carregar.side_effect = [OSError("offline"), instalado]
        modelo, nome = carregar_modelo("precisa", self.eventos)
        self.assertIs(modelo, instalado)
        self.assertIn("Small", nome)
        self.assertIn("indisponível", nome)
        self.carregar.assert_called_with("small", device="cpu", compute_type="int8", local_files_only=True)

    def test_ambos_indisponiveis(self):
        self.carregar.side_effect = [OSError("offline"), FileNotFoundError()]
        with self.assertRaisesRegex(RuntimeError, "offline"):
            carregar_modelo("precisa", self.eventos)

    def test_leve_carrega_small(self):
        modelo, nome = carregar_modelo("leve", self.eventos)
        self.assertIs(modelo, self.carregar.return_value)
        self.assertIn("Small", nome)
        self.carregar.assert_called_once_with("small", device="cpu", compute_type="int8")
