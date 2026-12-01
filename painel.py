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
    for estilo in (titulo, corpo, rotulo):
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
resposta = ui.CTkTextbox(app, height=96, corner_radius=16, fg_color=card,
                        font=corpo, wrap="word", state="disabled")
ui.CTkLabel(app, text="Sugestão de fala", font=rotulo, text_color=tinta).grid(
    row=4,column=0,sticky="w",padx=24,pady=(13,4))
resposta.grid(row=5,column=0,sticky="ew",padx=18)
base = linha(app)
base.grid(row=6,column=0,sticky="ew",padx=18,pady=16)
entrada = ui.CTkEntry(base, placeholder_text="Pergunte sobre a reunião…",font=corpo,height=42)
entrada.pack(side="left", expand=True, fill="x", padx=(0,8))
def escrever(campo, texto, limpar=False):
    campo.configure(state="normal")
    if limpar:
        campo.delete("1.0","end")
    campo.insert("end",texto)
    campo.see("end")
    campo.configure(state="disabled")
def perguntar(event=None):
    if botao.cget("state")=="disabled":
        return
    if not motor.historico:
        escrever(resposta,"Aguardando a primeira fala da reunião.",True)
        return
    pergunta = entrada.get().strip() or "O que eu digo agora? Sugira uma fala em primeira pessoa."
    contexto = "\n".join(motor.historico)[-8000:]
    botao.configure(state="disabled",text="Consultando…")
    threading.Thread(target=motor.consultar,args=(pergunta,contexto),daemon=True).start()
botao = ui.CTkButton(base,text="Sugerir fala",command=perguntar,fg_color=menta,text_color=sobre,
                     hover_color=("#28765C","#8ED7B3"),font=rotulo,height=42,corner_radius=14)
botao.pack(side="right")
entrada.bind("<Return>",perguntar)
def atualizar():
    while True:
        try:
            tipo, texto = motor.eventos.get_nowait()
        except queue.Empty:
            break
        if tipo=="fala":
            motor.historico.append(texto)
            escrever(falas,texto+"\n\n")
        elif tipo=="status":
            status.configure(text=texto)
        elif tipo=="resposta":
            escrever(resposta,texto,True)
            botao.configure(state="normal",text="Sugerir fala")
    app.after(100,atualizar)
def aparecer(passo=0):
    app.attributes("-alpha",alpha*(1-(1-passo/12)**3))
    if passo<12:
        app.after(16,aparecer,passo+1)
def fechar():
    motor.encerrar.set()
    try:
        guardar()
    finally:
        app.destroy()
app.protocol("WM_DELETE_WINDOW",fechar)
threading.Thread(target=motor.acompanhar,daemon=True).start()
atualizar()
aparecer()
app.mainloop()
