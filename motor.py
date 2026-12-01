import queue
import threading


import captura

eventos = queue.Queue()
encerrar = threading.Event()
historico = []


def acompanhar():
    captura.acompanhar(eventos, encerrar)


def solicitar_contexto():
    captura.solicitar_contexto(eventos)


def definir_pausa(pausar):
    captura.definir_pausa(pausar)
