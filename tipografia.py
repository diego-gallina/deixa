"""Disponibiliza as fontes incluídas apenas ao processo do Deixa."""
import ctypes
import ctypes.util
from pathlib import Path
import sys


def registrar_fontes():
    fontes = (Path(__file__).resolve().parent / "fontes").glob("*.ttf")
    if sys.platform == "win32":
        adicionar = ctypes.WinDLL("gdi32").AddFontResourceExW
        adicionar.argtypes = (ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p)
        for fonte in fontes:
            adicionar(str(fonte), 0x10, None)  # FR_PRIVATE
    elif sys.platform.startswith("linux"):
        biblioteca = ctypes.util.find_library("fontconfig")
        if biblioteca:
            adicionar = ctypes.CDLL(biblioteca).FcConfigAppFontAddFile
            adicionar.argtypes = (ctypes.c_void_p, ctypes.c_char_p)
            for fonte in fontes:
                adicionar(None, bytes(fonte))
