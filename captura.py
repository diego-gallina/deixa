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
_vocabulario = ""


def definir_vocabulario(texto):
    global _vocabulario
    with _estado:
        _vocabulario = " ".join(texto.split())[:180]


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


def transcrever_voz(modelo, voz, vocabulario=""):
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    # Silero confirma a presença de voz. O Whisper recebe o bloco original
    # para ouvir também as sílabas fracas que o detector pode ter ignorado.
    opcoes_vad = VadOptions(threshold=0.42, min_speech_duration_ms=80,
                            min_silence_duration_ms=600, speech_pad_ms=320)
    if not len(voz) or not get_speech_timestamps(voz, opcoes_vad):
        return ""
    duracao = len(voz) / 16000
    # Mantém o vocabulário curto para reservar contexto para a fala.
    termos = " ".join(vocabulario.split())
    if len(termos) > 300:
        termos = termos[:301].rsplit(" ", 1)[0][:300]
    opcoes = {"hotwords": termos} if termos else {}
    segmentos, _ = modelo.transcribe(
        voz, language="pt", beam_size=3, temperature=0, without_timestamps=True,
        condition_on_previous_text=False, vad_filter=False,
        max_new_tokens=min(208, 32 + math.ceil(duracao * 16)),
        # O Whisper descarta a hipótese quando há simultaneamente indício de
        # silêncio e baixa confiança na sequência de palavras.
        no_speech_threshold=0.55, log_prob_threshold=-0.9, **opcoes,
    )
    falas = []
    for segmento in segmentos:
        # Laços do decoder podem ter alta confiança mesmo repetindo dezenas
        # de tokens por segundo. Exija também forte redundância no texto.
        if (len(segmento.tokens) > max(32, duracao * 12)
                and segmento.compression_ratio > 3):
            continue
        falas.append(segmento.text.strip())
    return " ".join(falas).strip()


def carregar_modelo(perfil, eventos):
    from faster_whisper import WhisperModel

    if perfil == "precisa":
        eventos.put(("status", "Carregando Whisper Large V3 Turbo. Na primeira abertura, o download é de cerca de 1,6 GB…"))
        try:
            return WhisperModel("large-v3-turbo", device="cpu", compute_type="int8"), "Whisper Large V3 Turbo"
        except Exception as erro:
            # Uma instalação anterior pode continuar funcionando offline com o Small em cache.
            try:
                leve = WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)
            except Exception:
                raise RuntimeError(f"Whisper Precisa indisponível: {erro}. Confira a conexão ou selecione Leve e reabra.") from erro
            return leve, "Whisper Small · Precisa indisponível nesta sessão"
    eventos.put(("status", "Carregando Whisper Small…"))
    return WhisperModel("small", device="cpu", compute_type="int8"), "Whisper Small"


def acompanhar(eventos, encerrar, perfil="precisa"):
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
        modelo, nome_modelo = carregar_modelo(perfil, eventos)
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
                        nomes = " e ".join(d["name"] for d in dispositivos.values())
                        eventos.put(("status", f"Ouvindo {nomes} · {nome_modelo}"))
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
                with _estado:
                    vocabulario = _vocabulario
                fala = transcrever_voz(modelo, voz, vocabulario)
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
