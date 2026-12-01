"""Segmentação em quadros de 20 ms a 16 kHz; cada entrada de áudio tem seu estado."""
from collections import deque

AMOSTRAS_POR_QUADRO = 320


class Segmentador:
    def __init__(self, detector):
        self.detector = detector
        self.anteriores = deque(maxlen=12)
        self.resto = b""
        self.quadros = []
        self.silencio = 0
        self.voz = 0

    def fechar(self):
        # 60 ms positivos evitam entregar um clique isolado ao reconhecedor.
        saida = b"".join(self.quadros) if self.voz >= 3 else b""
        self.quadros.clear()
        self.anteriores.clear()
        self.silencio = self.voz = 0
        self.resto = b""
        return saida

    def receber(self, dados):
        tamanho = AMOSTRAS_POR_QUADRO * 2
        dados = self.resto + dados
        fim = len(dados) - len(dados) % tamanho
        for inicio in range(0, fim, tamanho):
            quadro = dados[inicio:inicio + tamanho]
            fala = self.detector(quadro, 16000)
            if not self.quadros:
                if not fala:
                    self.anteriores.append(quadro)
                    continue
                self.quadros.extend(self.anteriores)
                self.anteriores.clear()
            self.quadros.append(quadro)
            self.voz += int(fala)
            self.silencio = 0 if fala else self.silencio + 1
            # Uma pausa menor já serve depois de 8 s. Aos 15 s, libera o trecho.
            pausa = 10 if len(self.quadros) >= 400 else 22
            if self.silencio >= pausa or len(self.quadros) >= 750:
                trecho = self.fechar()
                if trecho:
                    yield trecho
        self.resto = dados[fim:]
