import json
import queue
import sys
import threading
import time
import tkinter.font as fonts
from pathlib import Path
from tkinter import messagebox

import customtkinter as ui

import consulta
import ferramentas_ui
import motor
from projetos import Memoria
from tipografia import registrar_fontes

pasta = Path(__file__).resolve().parent
prefs = pasta / "aparencia.json"
try:
    config = json.loads(prefs.read_text(encoding="utf-8"))
except (OSError, ValueError):
    config = {}

registrar_fontes()
ui.set_appearance_mode(config.get("tema", "dark"))
fundo = ("#F4F3EE", "#151B18")
card = ("#FFFEFA", "#202923")
suave = ("#E9ECE3", "#2A352D")
tinta = ("#143E30", "#C5EED2")
texto = ("#17241D", "#F3F5EC")
muted = ("#4B6355", "#ADC0AF")
menta = ("#255C42", "#BCE7B6")
sobre = ("#FFFFFF", "#162A1C")
hover = ("#DBE8D9", "#36493C")
app = ui.CTk(fg_color=fundo)
app.title("Deixa · Assistente de reunião")
app.geometry("700x760")
app.minsize(566, 620)
app.attributes("-topmost", True)
familias = set(fonts.families())
familia_base = "DM Sans" if "DM Sans" in familias else "Segoe UI"
familia = config.get("fonte", familia_base)
if familia not in familias:
    familia = familia_base
marca = ui.CTkFont(family="DM Serif Display" if "DM Serif Display" in familias else "Georgia", size=39)
corpo = ui.CTkFont(family=familia, size=15)
leitura = ui.CTkFont(family=familia, size=21)
rotulo = ui.CTkFont(family=familia, size=14, weight="bold")
miuda = ui.CTkFont(family=familia, size=12)
app.grid_columnconfigure(0, weight=1)
app.grid_rowconfigure(6, weight=1)

memoria = Memoria()
projetos = {p.nome: p for p in memoria.projetos()}
if not projetos:
    geral = memoria.criar_projeto("Geral")
    projetos[geral.nome] = geral
projeto = projetos.get(config.get("projeto"), projetos.get("Geral", next(iter(projetos.values()))))
sessao_ativa = True
revisao_pausada = []
geracao_sessao = 0
ocupado = False
transicao = None
inicio = 0.0
primeiro_texto = False
fontes_atuais = []


def guardar():
    prefs.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")


def linha(parent):
    return ui.CTkFrame(parent, fg_color="transparent")


def botao_suave(parent, nome, comando, largura):
    return ui.CTkButton(parent, text=nome, command=comando, width=largura, height=32,
                        corner_radius=9, fg_color=suave, text_color=tinta, hover_color=hover, font=rotulo)


def alternar():
    if ajustes.winfo_ismapped():
        ajustes.grid_remove()
    else:
        ajustes.grid()


topo = linha(app)
topo.grid(row=0, column=0, sticky="ew", padx=21, pady=(12, 5))
ui.CTkLabel(topo, text="Deixa", font=marca, text_color=tinta).pack(side="left")
botao_suave(topo, "Aparência", alternar, 82).pack(side="right")

ajustes = ui.CTkFrame(app, fg_color=card, corner_radius=12)
ajustes.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 6))


def tema(valor):
    config["tema"] = {"Claro": "light", "Escuro": "dark"}[valor]
    ui.set_appearance_mode(config["tema"])
    cores_da_transcricao()
    guardar()


temas = ui.CTkSegmentedButton(ajustes, values=["Claro", "Escuro"], command=tema)
temas.pack(side="left", padx=8, pady=8)
temas.set("Claro" if ui.get_appearance_mode() == "Light" else "Escuro")


def fonte(valor):
    for estilo in (corpo, rotulo, leitura, miuda):
        estilo.configure(family=valor)
    config["fonte"] = valor
    guardar()


opcoes = [f for f in dict.fromkeys([familia, "DM Sans", "Inter", "Segoe UI", "Georgia", "Cascadia Code"])
          if f in familias] or [familia]
menu = ui.CTkOptionMenu(ajustes, values=opcoes, command=fonte, width=127)
menu.pack(side="left", padx=4)
ui.CTkLabel(ajustes, text="Opacidade", font=miuda).pack(side="left", padx=4)


def opacidade(valor):
    config["alpha"] = float(valor)
    app.attributes("-alpha", float(valor))


slider = ui.CTkSlider(ajustes, from_=0.72, to=1, width=80, command=opacidade)
slider.pack(side="left", fill="x", expand=True, padx=8)
alpha = config.get("alpha", 0.97)
slider.set(alpha)
slider.bind("<ButtonRelease-1>", lambda e: guardar(), add="+")
ajustes.grid_remove()

barra = linha(app)
barra.grid(row=2, column=0, sticky="ew", padx=20, pady=(1, 4))


def agendar(acao, dados=None):
    global ocupado, transicao
    if ocupado:
        return
    ocupado = True
    transicao = (acao, dados)
    controles()
    if acao != "perguntar":
        motor.definir_pausa(True)
    motor.solicitar_contexto()


def trocar_projeto(nome):
    seletor.set(projeto.nome)
    if nome != projeto.nome:
        agendar("trocar", projetos[nome])


def criar_projeto():
    nome = ui.CTkInputDialog(title="Novo projeto", text="Nome do projeto").get_input()
    if not nome or not nome.strip():
        return
    try:
        novo = memoria.criar_projeto(nome.strip())
    except Exception as erro:
        messagebox.showerror("Projeto", str(erro), parent=app)
        return
    projetos[novo.nome] = novo
    seletor.configure(values=list(projetos))
    trocar_projeto(novo.nome)


ui.CTkLabel(barra, text="Projeto", font=miuda, text_color=muted).pack(side="left", padx=(0, 6))
seletor = ui.CTkOptionMenu(barra, values=list(projetos), command=trocar_projeto, width=169,
                           fg_color=card, button_color=suave, button_hover_color=hover, text_color=texto,
                           font=rotulo, dynamic_resizing=False)
seletor.set(projeto.nome)
seletor.pack(side="left")
novo_btn = botao_suave(barra, "+ Projeto", criar_projeto, 74)
novo_btn.pack(side="left", padx=5)


def abrir_web():
    origem = geracao_sessao

    def usar(busca, fontes):
        if origem != geracao_sessao or ocupado:
            messagebox.showinfo("Pesquisa", "Abra a pesquisa novamente na reunião atual.", parent=app)
            return
        pedir(busca, fontes)
    ferramentas_ui.abrir_web(app, usar)


web_btn = botao_suave(barra, "Web", abrir_web, 48)
web_btn.pack(side="right")
def revisar_pausa(ao_salvar=None):
    def salvo():
        revisao_pausada.clear()
        if ao_salvar:
            ao_salvar()
    ferramentas_ui.abrir_memoria(app, memoria, projeto, list(revisao_pausada), ao_salvar=salvo)


def abrir_memoria():
    if sessao_ativa:
        ferramentas_ui.abrir_memoria(app, memoria, projeto, list(motor.historico))
    else:
        revisar_pausa()


memo_btn = botao_suave(barra, "Memória", abrir_memoria, 72)
memo_btn.pack(side="right", padx=3)
docs_btn = botao_suave(barra, "Arquivos", lambda: ferramentas_ui.abrir_arquivos(app, projeto), 72)
docs_btn.pack(side="right")

faixa = linha(app)
faixa.grid(row=3, column=0, sticky="ew", padx=21, pady=(2, 8))
status = ui.CTkLabel(faixa, text="Preparando transcrição…", font=miuda, text_color=muted,
                     anchor="w", justify="left", wraplength=375)
status.pack(side="left", fill="x", expand=True)
sessao_btn = botao_suave(faixa, "Encerrar reunião", lambda: agendar("encerrar" if sessao_ativa else "iniciar"), 114)
sessao_btn.pack(side="right")

sugestao = ui.CTkFrame(app, fg_color=card, corner_radius=18)
sugestao.grid(row=4, column=0, sticky="ew", padx=17)
cabecalho = linha(sugestao)
cabecalho.pack(fill="x", padx=16, pady=(9, 0))
ui.CTkLabel(cabecalho, text="Sugestão de fala", font=rotulo, text_color=tinta).pack(side="left")
andamento = ui.CTkLabel(cabecalho, text="", font=miuda, text_color=muted)
andamento.pack(side="right")
resposta = ui.CTkTextbox(sugestao, height=117, corner_radius=12, fg_color="transparent", text_color=texto,
                         font=leitura, wrap="word", state="disabled", border_spacing=5, spacing2=4)
resposta.pack(fill="x", padx=10, pady=(0, 3))
barra_fontes = linha(sugestao)


def mostrar_fontes(itens):
    fontes_atuais[:] = itens
    for widget in barra_fontes.winfo_children():
        widget.destroy()
    if not itens:
        barra_fontes.pack_forget()
        return
    barra_fontes.pack(fill="x", padx=15, pady=(0, 8))
    ui.CTkLabel(barra_fontes, text="Fontes", font=miuda, text_color=muted).pack(side="left", padx=(0, 5))
    def abre(indice):
        ferramentas_ui.ver_fonte(app, itens[indice])
    if len(itens) <= 2:
        for i, item in enumerate(itens):
            nome = item["titulo"]
            limite = 48 if len(itens) == 1 else 25
            if len(nome) > limite:
                # Preserve o localizador (página, linha ou célula) no fim do rótulo.
                metade = (limite - 1) // 2
                legenda = nome[:metade] + "…" + nome[-metade:]
            else:
                legenda = nome
            botao_suave(barra_fontes, f"{i+1}. {legenda}", lambda i=i: abre(i), 74).pack(side="left", padx=2)
    else:
        nomes = [f"{i+1}. {item['titulo'][:50]}" for i, item in enumerate(itens)]
        opcoes = ui.CTkOptionMenu(barra_fontes, values=nomes, command=lambda nome: abre(nomes.index(nome)))
        opcoes.set(f"Consultar {len(itens)} fontes")
        opcoes.pack(side="left")


base = linha(app)
base.grid(row=5, column=0, sticky="ew", padx=19, pady=(9, 12))
entrada = ui.CTkEntry(base, placeholder_text="Pergunte sobre a reunião ou o projeto…", font=corpo, height=40)
entrada.pack(side="left", expand=True, fill="x", padx=(0, 7))


def escrever(campo, conteudo, *, limpar=False, acompanhar_fim=False):
    campo.configure(state="normal")
    if limpar:
        campo.delete("1.0", "end")
    campo.insert("end", conteudo)
    if acompanhar_fim:
        campo.see("end")
    elif limpar:
        campo.yview_moveto(0)
    campo.configure(state="disabled")


def controles():
    estado = "disabled" if ocupado else "normal"
    for widget in (botao, seletor, novo_btn, sessao_btn, web_btn):
        widget.configure(state=estado)
    sessao_btn.configure(text="Encerrar reunião" if sessao_ativa else "Nova reunião")


def pedir(pergunta, fontes):
    global inicio, primeiro_texto
    if ocupado:
        return
    inicio = time.perf_counter()
    primeiro_texto = False
    andamento.configure(text="Preparando o contexto…")
    escrever(resposta, "", limpar=True)
    mostrar_fontes([])
    agendar("perguntar", (pergunta, fontes))


def perguntar(event=None, *, usar_campo=True):
    pedir(entrada.get().strip() if usar_campo else "", [])


def consultar_com_fontes(alvo, pergunta, historico, web):
    try:
        locais = ferramentas_ui.fontes_locais(memoria, alvo, pergunta, historico)
        consulta.consultar(pergunta, historico, motor.eventos, motor.encerrar, fontes=[*locais, *web])
    except Exception as erro:
        motor.eventos.put(("erro_resposta", f"Erro ao preparar a sugestão: {erro}"))


botao = ui.CTkButton(base, text="Sugerir fala", command=perguntar, fg_color=menta, text_color=sobre,
                     hover_color=("#357152", "#A2D79F"), font=rotulo, height=40, width=109, corner_radius=10)
botao.pack(side="right")
entrada.bind("<Return>", perguntar)
painel = ui.CTkFrame(app, fg_color=card, corner_radius=17)
painel.grid(row=6, column=0, sticky="nsew", padx=17)
ui.CTkLabel(painel, text="Transcrição", font=rotulo, text_color=tinta).pack(anchor="w", padx=16, pady=(10, 0))
falas = ui.CTkTextbox(painel, fg_color="transparent", text_color=texto, font=corpo, wrap="word", state="disabled")
falas.pack(fill="both", expand=True, padx=10, pady=(0, 7))


def cores_da_transcricao():
    escuro = ui.get_appearance_mode() == "Dark"
    falas.tag_config("Microfone", foreground="#B1D5B5" if escuro else "#285D41", spacing1=7)
    falas.tag_config("Chamada", foreground="#DFC3AF" if escuro else "#794D34", spacing1=7)
    falas.tag_config("mensagem", lmargin1=7, lmargin2=7, spacing3=6)


def adicionar_fala(turno):
    origem, _, fala = turno.partition(":")
    acompanhar = falas.yview()[1] >= .98
    falas.configure(state="normal")
    falas.insert("end", origem + "\n", (origem,))
    falas.insert("end", fala.lstrip() + "\n", ("mensagem",))
    if acompanhar:
        falas.see("end")
    falas.configure(state="disabled")


cores_da_transcricao()
atalho = ui.CTkLabel(app, text="Enter envia a pergunta", font=miuda, text_color=muted)
atalho.grid(row=7, column=0, sticky="w", padx=20, pady=(1, 4))


def limpar_reuniao():
    global geracao_sessao
    geracao_sessao += 1
    motor.historico.clear()
    for campo in (resposta, falas):
        escrever(campo, "", limpar=True)
    entrada.delete(0, "end")
    andamento.configure(text="")
    mostrar_fontes([])


def apos_barreira():
    global projeto, sessao_ativa, ocupado, transicao
    if transicao is None:
        return
    acao, dados = transicao
    transicao = None
    historico = list(motor.historico)
    anterior = projeto
    if acao == "perguntar":
        pergunta, fontes = dados
        if pergunta or historico or fontes:
            threading.Thread(target=consultar_com_fontes, args=(projeto, pergunta, historico, fontes),
                             daemon=True).start()
            return
        escrever(resposta, "Aguardando a primeira fala. Você também pode perguntar sobre o projeto.", limpar=True)
        andamento.configure(text="")
    elif acao == "fechar":
        if not sessao_ativa:
            historico = list(revisao_pausada)
        if not historico:
            finalizar()
            return
        escolha = messagebox.askyesnocancel("Encerrar o Deixa", "Revisar o que deve ficar na memória do projeto?\n\n"
            "Sim — revisar antes de sair\nNão — sair e descartar a transcrição\nCancelar — voltar à reunião", parent=app)
        if escolha is None:
            motor.definir_pausa(not sessao_ativa)
        elif not escolha:
            finalizar()
            return
        else:
            sessao_ativa = False
            revisao_pausada[:] = historico
            limpar_reuniao()
            status.configure(text="Reunião encerrada · captura pausada")
            revisar_pausa(ao_salvar=finalizar)
    else:
        if acao == "trocar":
            if not sessao_ativa:
                historico = list(revisao_pausada)
            projeto = dados
            seletor.set(projeto.nome)
            config["projeto"] = projeto.nome
            guardar()
        revisao_pausada.clear()
        if acao == "iniciar":
            sessao_ativa = True
        elif acao == "encerrar":
            sessao_ativa = False
            revisao_pausada[:] = historico
        limpar_reuniao()
        motor.definir_pausa(not sessao_ativa)
        status.configure(text=audio_status if sessao_ativa else "Reunião encerrada · captura pausada")
        if historico and acao == "trocar":
            ferramentas_ui.abrir_memoria(app, memoria, anterior, historico)
        elif historico and acao == "encerrar":
            revisar_pausa()
    ocupado = False
    controles()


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
    global primeiro_texto, ocupado, audio_status
    trechos = []
    while not motor.encerrar.is_set():
        try:
            tipo, valor = motor.eventos.get_nowait()
        except queue.Empty:
            break
        if tipo == "fala" and sessao_ativa:
            motor.historico.append(valor)
            adicionar_fala(valor)
        elif tipo == "status":
            audio_status = valor
            if sessao_ativa:
                status.configure(text=valor)
        elif tipo == "atalho_status":
            atalho.configure(text=valor)
        elif tipo == "atalho" and not ocupado and sessao_ativa:
            trechos.clear()
            perguntar(usar_campo=False)
        elif tipo == "contexto_pronto":
            apos_barreira()
        elif tipo == "trecho":
            trechos.append(valor)
            if not primeiro_texto and valor.strip():
                primeiro_texto = True
                segundos = f"{time.perf_counter() - inicio:.1f}".replace(".", ",")
                andamento.configure(text=f"Primeiras palavras em {segundos} s")
        elif tipo == "fontes_resposta":
            mostrar_fontes(valor)
        elif tipo == "resposta_fim":
            ocupado = False
            controles()
        elif tipo == "erro_resposta":
            trechos.clear()
            escrever(resposta, valor, limpar=True)
            andamento.configure(text="Falha na consulta")
            ocupado = False
            controles()
    if motor.encerrar.is_set():
        return
    if trechos:
        escrever(resposta, "".join(trechos))
    if fechar_apos_operacao and not ocupado:
        fechar()
    app.after(35, atualizar)


def aparecer(passo=0):
    app.attributes("-alpha", alpha * (1 - (1 - passo / 12) ** 3))
    if passo < 12:
        app.after(16, aparecer, passo + 1)


def finalizar():
    motor.encerrar.set()
    try:
        guardar()
    finally:
        app.destroy()


def fechar():
    global fechar_apos_operacao
    if ocupado:
        fechar_apos_operacao = True
        return
    fechar_apos_operacao = False
    agendar("fechar")


fechar_apos_operacao = False
audio_status = "Preparando captura…"
app.protocol("WM_DELETE_WINDOW", fechar)
threading.Thread(target=motor.acompanhar, daemon=True).start()
threading.Thread(target=consulta.aquecer, daemon=True).start()
if sys.platform == "win32":
    threading.Thread(target=ouvir_atalho, daemon=True).start()
atualizar()
aparecer()
app.mainloop()
