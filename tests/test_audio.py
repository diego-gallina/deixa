import queue
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy
import scipy.signal

import captura
from segmentos import Segmentador


SILENCIO = bytes(640)
VOZ = b"\x00\x10" * 320


class TesteSegmentacao(unittest.TestCase):
    def setUp(self):
        self.s = Segmentador(lambda quadro, taxa: quadro != SILENCIO)

    def test_pausa_interna_e_inicio_preservados(self):
        primeira = SILENCIO * 26 + VOZ * 30 + SILENCIO * 25 + VOZ * 8
        self.assertEqual(list(self.s.receber(primeira[:167])), [])
        self.assertEqual(list(self.s.receber(primeira[167:])), [])
        self.assertEqual(list(self.s.receber(SILENCIO * 35)),
                         [SILENCIO * 12 + VOZ * 30 + SILENCIO * 25 + VOZ * 8 + SILENCIO * 35])

    def test_descarta_silencio_e_impulso(self):
        self.assertEqual(list(self.s.receber(SILENCIO * 300 + VOZ + SILENCIO * 40)), [])

    def test_limita_monologo_e_entrega_resto_no_clique(self):
        self.assertEqual(list(self.s.receber(VOZ * 760)), [VOZ * 750])
        self.assertEqual(self.s.fechar(), VOZ * 10)
        self.assertEqual(self.s.fechar(), b"")


class TesteConfirmacaoNeural(unittest.TestCase):
    def setUp(self):
        self.detector = Mock(return_value=[dict(start=1600, end=6400)])
        self.vad = SimpleNamespace(get_speech_timestamps=self.detector, VadOptions=dict)
        self.enterContext(patch.dict("sys.modules", {"faster_whisper.vad": self.vad}))

    def test_silencio_dispensa_decoder(self):
        self.detector.return_value = []
        modelo = Mock()
        self.assertEqual(captura.transcrever_voz(modelo, numpy.zeros(16000, numpy.float32)), "")
        modelo.transcribe.assert_not_called()

    def test_preserva_audio_integral_quando_silero_detecta_so_parte(self):
        modelo = Mock()
        modelo.transcribe.return_value = ([], None)
        voz = numpy.ones(16000, numpy.float32)
        captura.transcrever_voz(modelo, voz)
        self.assertIs(voz, modelo.transcribe.call_args.args[0])
        self.assertFalse(modelo.transcribe.call_args.kwargs["vad_filter"])

    def test_vocabulario_somente_quando_configurado_e_limitado(self):
        modelo = Mock()
        modelo.transcribe.return_value = ([], SimpleNamespace(duration_after_vad=0))
        voz = numpy.zeros(16000, numpy.float32)
        captura.transcrever_voz(modelo, voz, "  \n ")
        self.assertNotIn("hotwords", modelo.transcribe.call_args.kwargs)
        captura.transcrever_voz(modelo, voz, "   Meetily,\n   Deixa")
        self.assertEqual(modelo.transcribe.call_args.kwargs["hotwords"], "Meetily, Deixa")
        captura.transcrever_voz(modelo, voz, "Palavra " * 100)
        self.assertLessEqual(len(modelo.transcribe.call_args.kwargs["hotwords"]), 300)

    def test_descarta_laco_impossivel_pela_duracao(self):
        modelo = Mock()
        repetido = SimpleNamespace(text=" ah" * 100, tokens=[1] * 100, compression_ratio=12)
        modelo.transcribe.return_value = ([repetido], SimpleNamespace(duration_after_vad=2.4))
        self.assertEqual(captura.transcrever_voz(modelo, numpy.ones(38400, numpy.float32)), "")

    def test_aceita_nome_e_sigla_quando_ha_voz(self):
        modelo = Mock()
        modelo.transcribe.return_value = (
            [SimpleNamespace(text=" Amara", tokens=[1], compression_ratio=1),
             SimpleNamespace(text=" e TI.", tokens=[2, 3], compression_ratio=1)],
            SimpleNamespace(duration_after_vad=1.3),
        )
        self.assertEqual(captura.transcrever_voz(modelo, numpy.ones(16000, numpy.float32)), "Amara e TI.")


class TesteBarreira(unittest.TestCase):
    def test_sem_captura(self):
        eventos = queue.Queue()
        captura.solicitar_contexto(eventos)
        self.assertEqual(eventos.get(timeout=1), ("contexto_pronto", ""))

    def _simular_dispositivos(self, falha, testar_pausa=False):
        eventos, parar = queue.Queue(), threading.Event()
        callbacks = {}
        parados = queue.Queue()
        iniciados = queue.Queue()
        assert_false = self.assertFalse
        class Audio:
            def get_default_input_device_info(self):
                return dict(name="Mic", index=0, maxInputChannels=1, defaultSampleRate=16000)

            def get_default_wasapi_loopback(self):
                return dict(name="Fone", index=1, maxInputChannels=1, defaultSampleRate=16000)

            def open(self, **dados):
                assert_false(dados["start"])
                indice = dados["input_device_index"]
                callbacks[indice] = dados["stream_callback"]
                return SimpleNamespace(close=lambda: None, start_stream=lambda: iniciados.put(indice),
                                       stop_stream=lambda: parados.put(indice))

            def terminate(self):
                pass

        class Modelo:
            def transcribe(self, voz, **kwargs):
                if falha:
                    raise RuntimeError("falha simulada")
                amplitudes = sorted(set((voz * 32768).astype(int)))
                return [SimpleNamespace(text=str([int(a) for a in amplitudes]), tokens=[1], compression_ratio=1)], SimpleNamespace(duration_after_vad=0.1)

        fakes = {
            "pyaudiowpatch": SimpleNamespace(PyAudio=Audio, paInt16=8, paContinue=0),
            "faster_whisper": SimpleNamespace(WhisperModel=lambda *args, **kwargs: Modelo()),
            "faster_whisper.vad": SimpleNamespace(VadOptions=dict, get_speech_timestamps=lambda v, o: [1]),
            "webrtcvad": SimpleNamespace(Vad=lambda modo: SimpleNamespace(is_speech=lambda q, t: q != SILENCIO))
        }
        with patch.dict("sys.modules", fakes):
            thread = threading.Thread(target=captura.acompanhar, args=(eventos, parar), daemon=True)
            thread.start()
            try:
                self.assertEqual(eventos.get(timeout=5)[0], "status")
                self.assertIn("Ouvindo", eventos.get(timeout=5)[1])
                self.assertEqual({iniciados.get(timeout=3), iniciados.get(timeout=3)}, {0, 1})
                for cb in callbacks.values():
                    cb(VOZ * 5, 1600, {}, 0)
                captura.solicitar_contexto(eventos)
                tipos = []
                while "contexto_pronto" not in tipos:
                    tipos.append(eventos.get(timeout=5)[0])
                if testar_pausa:
                    captura.definir_pausa(True)
                    # Simula também um callback já em voo entre o clique e stop_stream.
                    callbacks[0](b"\x00\x20" * 1600, 1600, {}, 0)
                    self.assertEqual({parados.get(timeout=3), parados.get(timeout=3)}, {0, 1})
                    for cb in callbacks.values():
                        cb(b"\x00\x20" * 1600, 1600, {}, 0)
                    captura.solicitar_contexto(eventos)
                    self.assertEqual(eventos.get(timeout=3), ("contexto_pronto", ""))
                    captura.definir_pausa(False)
                    self.assertIn("Ouvindo", eventos.get(timeout=3)[1])
                    self.assertEqual({iniciados.get(timeout=3), iniciados.get(timeout=3)}, {0, 1})
                    callbacks[0](b"\x00\x30" * 1600, 1600, {}, 0)
                    captura.solicitar_contexto(eventos)
                    self.assertEqual(eventos.get(timeout=3), ("fala", "Microfone: [12288]"))
                    self.assertEqual(eventos.get(timeout=3)[0], "contexto_pronto")
                return tipos
            finally:
                parar.set()
                thread.join(timeout=4)
                captura.definir_pausa(False)
                self.assertFalse(thread.is_alive())

    def test_barreira_apos_falas_dos_dois_canais(self):
        self.assertEqual(self._simular_dispositivos(False), ["fala", "fala", "contexto_pronto"])

    def test_falha_transcricao_libera_barreira(self):
        self.assertEqual(self._simular_dispositivos(True), ["status", "contexto_pronto"])

    def test_pausa_interrompe_dispositivos_e_nao_mistura_sessoes(self):
        self._simular_dispositivos(False, testar_pausa=True)
