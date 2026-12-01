import sys
import time

import consulta
import motor
import json
from pathlib import Path
import threading
import queue
import tkinter.font as fonts
import customtkinter as ui

pasta = Path(__file__).resolve().parent
prefs = pasta / "aparencia.json"
try:
    config = json.loads(prefs.read_text(encoding="utf-8"))
except (OSError, ValueError):
    config = {}
ui.set_appearance_mode(config.get("tema", "dark"))
fundo = ("#EFF2F0", "#131917")
card = ("#FFFFFF", "#202825")
tinta = ("#163A30", "#BAEAD4")
menta = ("#195B47", "#ACE7CA")
sobre = ("#FFFFFF", "#10291F")
app = ui.CTk(fg_color=fundo)
app.title("Deixa · Assistente de reunião")
app.geometry("610x660")
app.minsize(520, 590)
app.attributes("-topmost", True)
familias = sorted(f for f in fonts.families() if not f.startswith("@"))
familia = config.get("fonte", "Segoe UI Variable Text")
if familia not in familias:
    familia = "Segoe UI"
titulo = ui.CTkFont(family=familia, size=25, weight="bold")
corpo = ui.CTkFont(family=familia, size=15)
leitura = ui.CTkFont(family=familia, size=19)
rotulo = ui.CTkFont(family=familia, size=13, weight="bold")
app.grid_columnconfigure(0, weight=1)
app.grid_rowconfigure(3, weight=1)

def guardar():
    prefs.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

def linha(parent):
    return ui.CTkFrame(parent, fg_color="transparent")

topo = linha(app)
topo.grid(row=0, column=0, sticky="ew", padx=22, pady=(16, 0))
ui.CTkLabel(topo, text="Deixa", font=titulo, text_color=tinta).pack(side="left")
def alternar():
    if ajustes.winfo_ismapped():
        ajustes.grid_remove()
    else:
        ajustes.grid()

ui.CTkButton(topo, text="Aparência", width=94, corner_radius=18, font=rotulo,
             fg_color=card, text_color=tinta, hover_color=("#DCEAE2","#34473E"),
             command=alternar).pack(side="right")
ajustes = ui.CTkFrame(app, fg_color=card, corner_radius=16)
ajustes.grid(row=1, column=0, sticky="ew", padx=22, pady=(8,0))
def tema(valor):
    config["tema"] = {"Claro":"light", "Escuro":"dark"}[valor]
    ui.set_appearance_mode(config["tema"])
    guardar()
temas = ui.CTkSegmentedButton(ajustes, values=["Claro","Escuro"], command=tema)
temas.pack(side="left", padx=8, pady=8)
temas.set("Claro" if ui.get_appearance_mode()=="Light" else "Escuro")
def fonte(valor):
    for estilo in (titulo, corpo, rotulo, leitura):
        estilo.configure(family=valor)
    config["fonte"] = valor
    guardar()
opcoes = [f for f in dict.fromkeys([familia, "Segoe UI", "Georgia", "Cascadia Code",
                                    "Calibri", "Inter", "Arial"]) if f in familias]
menu = ui.CTkOptionMenu(ajustes, values=opcoes, command=fonte, width=135)
menu.pack(side="left", padx=5)
ui.CTkLabel(ajustes, text="Opacidade").pack(side="left", padx=4)
def opacidade(valor):
    config["alpha"] = float(valor)
    app.attributes("-alpha", float(valor))
slider = ui.CTkSlider(ajustes, from_=0.72, to=1, width=80, command=opacidade)
slider.pack(side="left", fill="x", expand=True, padx=8)
alpha = config.get("alpha", 0.97)
slider.set(alpha)
slider.bind("<ButtonRelease-1>", lambda e: guardar(), add="+")
ajustes.grid_remove()
status = ui.CTkLabel(app, text="Preparando transcrição…", font=corpo,
                     anchor="w", justify="left", wraplength=470)
status.grid(row=2,column=0, sticky="ew", padx=24, pady=9)
painel = ui.CTkFrame(app, fg_color=card, corner_radius=20)
painel.grid(row=3,column=0, sticky="nsew", padx=18)
ui.CTkLabel(painel, text="Transcrição", font=rotulo, text_color=tinta).pack(anchor="w",padx=18,pady=(12,0))
falas = ui.CTkTextbox(painel, fg_color="transparent", font=corpo, wrap="word", state="disabled")
falas.pack(fill="both", expand=True, padx=12, pady=8)
cabecalho = linha(app)
cabecalho.grid(row=4, column=0, sticky="ew", padx=24, pady=(12, 3))
ui.CTkLabel(cabecalho, text="Sugestão de fala", font=rotulo, text_color=tinta).pack(side="left")
andamento = ui.CTkLabel(cabecalho, text="", font=rotulo, text_color=tinta)
andamento.pack(side="right")
resposta = ui.CTkTextbox(app, height=134, corner_radius=16, fg_color=card,
                         font=leitura, wrap="word", state="disabled",
                         border_spacing=12, spacing2=3)
resposta.grid(row=5, column=0, sticky="ew", padx=18)
base = linha(app)
base.grid(row=6, column=0, sticky="ew", padx=18, pady=(12, 3))
entrada = ui.CTkEntry(base, placeholder_text="Pergunte sobre a reunião…", font=corpo, height=42)
entrada.pack(side="left", expand=True, fill="x", padx=(0, 8))

def escrever(campo, texto, *, limpar=False, acompanhar_fim=False):
    campo.configure(state="normal")
    if limpar:
        campo.delete("1.0", "end")
    campo.insert("end", texto)
    if acompanhar_fim:
        campo.see("end")
    elif limpar:
        campo.yview_moveto(0)
    campo.configure(state="disabled")

pedido = None
inicio = 0.0
primeiro_texto = False

def perguntar(event=None, *, usar_campo=True):
    global pedido, inicio, primeiro_texto
    if botao.cget("state") == "disabled":
        return
    pedido = entrada.get().strip() if usar_campo else ""
    inicio = time.perf_counter()
    primeiro_texto = False
    botao.configure(state="disabled")
    andamento.configure(text="Transcrevendo o trecho recente…")
    escrever(resposta, "", limpar=True)
    motor.solicitar_contexto()

def consultar_contexto():
    global pedido
    if pedido is None:
        return
    pergunta = pedido
    pedido = None
    if not motor.historico:
        escrever(resposta, "Aguardando a primeira fala da reunião.", limpar=True)
        andamento.configure(text="")
        botao.configure(state="normal")
        return
    andamento.configure(text="Preparando sua fala…")
    threading.Thread(target=consulta.consultar,
                     args=(pergunta, list(motor.historico), motor.eventos, motor.encerrar),
                     daemon=True).start()

botao = ui.CTkButton(base, text="Sugerir fala", command=perguntar, fg_color=menta, text_color=sobre,
                     hover_color=("#28765C", "#8ED7B3"), font=rotulo, height=42, corner_radius=14)
botao.pack(side="right")
entrada.bind("<Return>", perguntar)
atalho = ui.CTkLabel(app, text="Enter envia a pergunta", font=rotulo, text_color=tinta)
atalho.grid(row=7, column=0, sticky="w", padx=23, pady=(0, 7))

def ouvir_atalho():
    # O Windows entrega WM_HOTKEY à fila da thread que registrou a combinação.
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    identificador = 1
    mod_control, mod_alt, mod_norepeat = 0x2, 0x1, 0x4000
    wm_hotkey, vk_space, pm_remove = 0x312, 0x20, 1
    if not user32.RegisterHotKey(None, identificador, mod_control | mod_alt | mod_norepeat, vk_space):
        motor.eventos.put(("atalho_status", "Atalho global indisponível · Use o botão Sugerir fala"))
        return
    try:
        motor.eventos.put(("atalho_status", "Ctrl + Alt + Espaço sugere uma fala · Enter envia a pergunta"))
        mensagem = wintypes.MSG()
        while not motor.encerrar.wait(0.025):
            while user32.PeekMessageW(ctypes.byref(mensagem), None, wm_hotkey, wm_hotkey, pm_remove):
                if mensagem.wParam == identificador:
                    motor.eventos.put(("atalho", ""))
    finally:
        user32.UnregisterHotKey(None, identificador)

def atualizar():
    global primeiro_texto
    trechos = []
    while True:
        try:
            tipo, texto = motor.eventos.get_nowait()
        except queue.Empty:
            break
        if tipo == "fala":
            motor.historico.append(texto)
            escrever(falas, texto + "\n\n", acompanhar_fim=True)
        elif tipo == "status":
            status.configure(text=texto)
        elif tipo == "atalho_status":
            atalho.configure(text=texto)
        elif tipo == "atalho" and botao.cget("state") != "disabled":
            trechos.clear()
            perguntar(usar_campo=False)
        elif tipo == "contexto_pronto":
            consultar_contexto()
        elif tipo == "trecho":
            trechos.append(texto)
            if not primeiro_texto and texto.strip():
                primeiro_texto = True
                segundos = f"{time.perf_counter() - inicio:.1f}".replace(".", ",")
                andamento.configure(text=f"Primeiras palavras em {segundos} s")
        elif tipo == "resposta_fim":
            botao.configure(state="normal")
        elif tipo == "erro_resposta":
            trechos.clear()
            escrever(resposta, texto, limpar=True)
            andamento.configure(text="Falha na consulta")
            botao.configure(state="normal")
    if trechos:
        escrever(resposta, "".join(trechos))
    app.after(35, atualizar)

def aparecer(passo=0):
    app.attributes("-alpha", alpha * (1 - (1 - passo / 12) ** 3))
    if passo < 12:
        app.after(16, aparecer, passo + 1)

def fechar():
    motor.encerrar.set()
    try:
        guardar()
    finally:
        app.destroy()

app.protocol("WM_DELETE_WINDOW", fechar)
threading.Thread(target=motor.acompanhar, daemon=True).start()
threading.Thread(target=consulta.aquecer, daemon=True).start()
if sys.platform == "win32":
    threading.Thread(target=ouvir_atalho, daemon=True).start()
atualizar()
aparecer()
app.mainloop()
