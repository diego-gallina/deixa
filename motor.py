import queue
import threading


import captura

eventos = queue.Queue()
encerrar = threading.Event()
historico = []


def acompanhar(perfil="precisa"):
    captura.acompanhar(eventos, encerrar, perfil)


def definir_vocabulario(texto):
    captura.definir_vocabulario(texto)


def solicitar_contexto():
    captura.solicitar_contexto(eventos)


def definir_pausa(pausar):
    captura.definir_pausa(pausar)
