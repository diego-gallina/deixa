import unittest

from segmentos import Segmentador


SILENCIO = bytes(640)
ANA = b"\x10\x00" * 320
BRUNO = b"\x20\x00" * 320


class TesteCorteNaPausa(unittest.TestCase):
    def setUp(self):
        self.s = Segmentador(lambda quadro, taxa: quadro != SILENCIO)

    def test_corta_na_pausa_mais_recente_sem_perder_nem_repetir_audio(self):
        ate_segunda_pausa = ANA * 610 + SILENCIO * 12 + BRUNO * 90
        audio = ate_segunda_pausa + SILENCIO * 10 + ANA * 80
        trechos = []
        for pos in range(0, len(audio), 797):
            trechos.extend(self.s.receber(audio[pos:pos + 797]))
        self.assertEqual(trechos, [ate_segunda_pausa + SILENCIO * 5])
        self.assertEqual(self.s.fechar(), SILENCIO * 5 + ANA * 80)
        self.assertEqual(self.s.fechar(), b"")

    def test_flush_imediato_preserva_primeiro_quadro_da_fala_seguinte(self):
        partes = list(self.s.receber(ANA * 739 + SILENCIO * 10 + BRUNO))
        self.assertEqual(partes, [ANA * 739 + SILENCIO * 5])
        self.assertEqual(self.s.fechar(), SILENCIO * 5 + BRUNO)
        self.assertEqual(list(self.s.receber(BRUNO + SILENCIO * 35)), [])

    def test_fala_longa_sem_pausa_adequada_respeita_15_segundos(self):
        audio = ANA * 450 + SILENCIO * 25 + BRUNO * 175 + SILENCIO * 2 + ANA * 900
        partes = list(self.s.receber(audio))
        self.assertEqual([len(p) for p in partes], [750 * 640] * 2)
        self.assertEqual(b"".join(partes) + self.s.fechar(), audio)
