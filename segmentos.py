"""Segmentação em quadros de 20 ms a 16 kHz; cada entrada de áudio tem seu estado."""
from collections import deque

AMOSTRAS_POR_QUADRO = 320
QUADROS_DE_PAUSA = 35  # 700 ms
LIMITE = 750  # 15 s
INICIO_DA_BUSCA = 600  # últimos 3 s do trecho
PAUSA_CURTA = 10  # 200 ms classificados como silêncio


class Segmentador:
    def __init__(self, detector):
        self.detector = detector
        self.anteriores = deque(maxlen=12)
        self.resto = b""
        self.quadros = []
        self.silencio = 0
        self.voz = 0
        self.corte = None
        self.minimo_de_voz = 3

    def fechar(self):
        # 60 ms positivos evitam entregar um clique isolado ao reconhecedor.
        saida = b"".join(self.quadros) if self.voz >= self.minimo_de_voz else b""
        self.quadros.clear()
        self.anteriores.clear()
        self.silencio = self.voz = 0
        self.resto = b""
        self.corte = None
        self.minimo_de_voz = 3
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
            if len(self.quadros) >= INICIO_DA_BUSCA and self.silencio >= PAUSA_CURTA:
                # Dividir no meio da pausa dá contexto acústico aos dois lados.
                self.corte = (len(self.quadros) - self.silencio // 2, self.voz)
            if len(self.quadros) == LIMITE and self.corte and self.silencio < QUADROS_DE_PAUSA:
                fim_da_fala, positivos = self.corte
                trecho = b"".join(self.quadros[:fim_da_fala])
                del self.quadros[:fim_da_fala]
                self.voz -= positivos
                self.silencio = min(self.silencio, len(self.quadros))
                self.corte = None
                # A cauda já pertence a uma fala confirmada, mesmo num flush imediato.
                self.minimo_de_voz = 1
                yield trecho
            elif self.silencio >= QUADROS_DE_PAUSA or len(self.quadros) >= LIMITE:
                trecho = self.fechar()
                if trecho:
                    yield trecho
        self.resto = dados[fim:]
