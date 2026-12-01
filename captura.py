import math
import queue
import threading
import time
from contextlib import ExitStack

from segmentos import QUADROS_DE_PAUSA, Segmentador


class CanalCaptura:
    """Reserva espaço para comandos mesmo quando as filas de áudio estão cheias."""
    def __init__(self):
        self.entrada = queue.SimpleQueue()
        self.trechos = queue.SimpleQueue()
        self.vagas_audio = threading.BoundedSemaphore(240)
        self.vagas_voz = threading.BoundedSemaphore(16)
        self.parar = threading.Event()
        self.perdeu_audio = threading.Event()
        self.pedidos = 0


_estado = threading.Lock()
_ativo = None
_pausado = threading.Event()


def definir_pausa(pausar):
    # Sincroniza a borda da sessão com a inserção de blocos pelos callbacks.
    with _estado:
        if pausar:
            _pausado.set()
        else:
            _pausado.clear()


def solicitar_contexto(eventos):
    with _estado:
        if _ativo is None:
            eventos.put(("contexto_pronto", ""))
        else:
            _ativo.pedidos += 1
            _ativo.entrada.put(("contexto",))


def _separar(canal, origens):
    try:
        import numpy as np
        import webrtcvad
        from scipy.signal import resample_poly

        cortes = {nome: Segmentador(webrtcvad.Vad(1).is_speech) for nome in origens}
        ultima = {}
        sequencias = {}

        def enviar(origem, trecho):
            if trecho:
                if canal.vagas_voz.acquire(False):
                    canal.trechos.put(("voz", origem, trecho))
                else:
                    canal.perdeu_audio.set()

        while not canal.parar.is_set():
            try:
                item = canal.entrada.get(timeout=0.12)
            except queue.Empty:
                item = ("ocioso",)
            if item[0] == "audio":
                canal.vagas_audio.release()
            instante = item[2] if item[0] == "audio" else time.monotonic()
            # Alguns drivers deixam de entregar quadros quando a saída fica muda.
            for nome, ultimo in sorted(ultima.items(), key=lambda par: par[1]):
                if item[0] == "contexto" or instante - ultimo > QUADROS_DE_PAUSA * 0.020:
                    enviar(nome, cortes[nome].fechar())
                    del ultima[nome]
            if item[0] == "contexto":
                canal.trechos.put(("contexto",))
            if item[0] != "audio":
                continue
            _, origem, _, numero, taxa, canais, dados = item
            if numero != sequencias.get(origem, numero - 1) + 1:
                enviar(origem, cortes[origem].fechar())
            sequencias[origem] = numero
            ultima[origem] = instante
            amostras = np.frombuffer(dados, dtype="<i2").reshape(-1, canais)
            mono = amostras.mean(axis=1, dtype=np.float32)
            if taxa != 16000:
                divisor = math.gcd(taxa, 16000)
                mono = resample_poly(mono, 16000 // divisor, taxa // divisor)
            pcm = np.clip(np.rint(mono), -32768, 32767).astype("<i2").tobytes()
            for trecho in cortes[origem].receber(pcm):
                enviar(origem, trecho)
    except Exception as erro:
        canal.trechos.put(("erro", erro))


def acompanhar(eventos, encerrar):
    global _ativo
    canal = CanalCaptura()

    def capturar(origem, taxa, canais):
        numero = 0

        def callback(dados, quadros, tempo, status):
            nonlocal numero
            with _estado:
                if _pausado.is_set():
                    return None, pa.paContinue
                numero += 1
                if status:
                    canal.perdeu_audio.set()
                if canal.vagas_audio.acquire(False):
                    canal.entrada.put(("audio", origem, time.monotonic(), numero, taxa, canais, dados))
                else:
                    canal.perdeu_audio.set()
            return None, pa.paContinue
        return callback

    try:
        import numpy as np
        import pyaudiowpatch as pa
        from faster_whisper import WhisperModel

        eventos.put(("status", "Carregando Whisper…"))
        modelo = WhisperModel("small", device="cpu", compute_type="int8")
        with ExitStack() as recursos:
            audio = pa.PyAudio()
            recursos.callback(audio.terminate)
            dispositivos = {
                "Microfone": audio.get_default_input_device_info(),
                "Chamada": audio.get_default_wasapi_loopback(),
            }
            fluxos = []
            for nome, dispositivo in dispositivos.items():
                taxa = int(dispositivo["defaultSampleRate"])
                canais = min(2, int(dispositivo["maxInputChannels"]))
                fluxo = audio.open(format=pa.paInt16, channels=canais, rate=taxa,
                                   input=True, start=False, input_device_index=int(dispositivo["index"]),
                                   frames_per_buffer=max(1, taxa // 10),
                                   stream_callback=capturar(nome, taxa, canais))
                recursos.callback(fluxo.close)
                fluxos.append(fluxo)
            threading.Thread(target=_separar, args=(canal, dispositivos), daemon=True).start()
            with _estado:
                _ativo = canal
            ouvindo = False
            while not encerrar.is_set():
                deve_ouvir = not _pausado.is_set()
                if deve_ouvir != ouvindo:
                    for fluxo in fluxos:
                        if deve_ouvir:
                            fluxo.start_stream()
                        else:
                            fluxo.stop_stream()
                    ouvindo = deve_ouvir
                    if ouvindo:
                        eventos.put(("status", "Ouvindo " + " e ".join(d["name"] for d in dispositivos.values())))
                if canal.perdeu_audio.is_set():
                    canal.perdeu_audio.clear()
                    eventos.put(("status", "Houve perda de áudio. A captura continua."))
                try:
                    item = canal.trechos.get(timeout=0.15)
                except queue.Empty:
                    continue
                if item[0] == "erro":
                    raise item[1]
                if item[0] == "contexto":
                    with _estado:
                        canal.pedidos -= 1
                        eventos.put(("contexto_pronto", ""))
                    continue
                _, origem, trecho = item
                canal.vagas_voz.release()
                voz = np.frombuffer(trecho, dtype="<i2").astype(np.float32) / 32768
                segmentos, _ = modelo.transcribe(voz, language="pt", beam_size=3,
                                                 temperature=0, without_timestamps=True,
                                                 condition_on_previous_text=False)
                fala = " ".join(s.text.strip() for s in segmentos).strip()
                if fala:
                    eventos.put(("fala", f"{origem}: {fala}"))
    except Exception as erro:
        eventos.put(("status", f"Falha na captura ou transcrição: {erro}"))
    finally:
        canal.parar.set()
        with _estado:
            _ativo = None
            for _ in range(canal.pedidos):
                eventos.put(("contexto_pronto", ""))
