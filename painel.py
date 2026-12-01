import json
import queue
import sqlite3
import sys
import threading
import time
import tkinter.font as fonts
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox
from PIL import Image, ImageDraw

import customtkinter as ui

import consulta
import ferramentas_ui
import motor
from projetos import Memoria
from tipografia import registrar_fontes

from tema import (FUNDO as fundo, CARD as card, CAMADA as suave, TEXTO as texto,
                  SECUNDARIO as muted, ACENTO as acento, INVERSO as sobre,
                  BORDA as borda, HOVER as hover, HOVER_ACENTO)

pasta = Path(__file__).resolve().parent
prefs = pasta / "aparencia.json"
try:
    config = json.loads(prefs.read_text(encoding="utf-8"))
except (OSError, ValueError):
    config = {}

perfil_atual = config.get("transcricao", "precisa")
if perfil_atual not in ("leve", "precisa"):
    perfil_atual = "precisa"

registrar_fontes()
ui.set_appearance_mode(config.get("tema", "dark"))
app = ui.CTk(fg_color=fundo)
app.title("Deixa · Assistente de reunião")
app.geometry("614x270")
app.minsize(520, 180)
app.attributes("-topmost", True)
familias = set(fonts.families())
familia_base = "DM Sans" if "DM Sans" in familias else "Segoe UI"
familia = config.get("fonte", familia_base)
if familia not in familias:
    familia = familia_base
marca = ui.CTkFont(family=familia_base, size=23, weight="bold")
corpo = ui.CTkFont(family=familia, size=15)
leitura = ui.CTkFont(family=familia, size=22)
rotulo = ui.CTkFont(family=familia, size=14, weight="bold")
miuda = ui.CTkFont(family=familia, size=12)
app.grid_columnconfigure(0, weight=1)
app.grid_rowconfigure(3, weight=1)
transcricao_aberta = False
ferramentas_abertas = False
ajustes_abertos = False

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


@dataclass(frozen=True)
class Sugestao:
    rotulo: str
    pergunta: str
    fala: str
    fontes: tuple
    tempo: str


sugestoes = []
indice_sugestao = -1
contexto_atual = ("Conversa", "")


def guardar():
    prefs.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")


def linha(parent):
    return ui.CTkFrame(parent, fg_color="transparent")


def botao_suave(parent, nome, comando, largura):
    return ui.CTkButton(parent, text=nome, command=comando, width=largura, height=29,
                        corner_radius=7, fg_color=suave, text_color=texto, hover_color=hover, font=miuda)


def redimensionar(prioridade="ferramentas"):
    """Adapta à área solicitada pelos painéis, inclusive no dimensionamento do Windows."""
    app.update_idletasks()
    # A geometria do CTk é expressa em unidades lógicas. O Tk mede os widgets em pixels.
    escala = app.winfo_fpixels("1i") / 96 if sys.platform == "win32" else 1
    if app.winfo_width() > 1:
        geometria = app.geometry().split("+")[0].split("-")[0]
        largura = int(geometria.split("x")[0])
        escala = app.winfo_width() / max(1, largura)
    else:
        largura = 614
    altura = round(app.winfo_reqheight() / escala)
    maximo = max(200, round(app.winfo_screenheight() / escala) - 80)
    if transcricao_aberta and ferramentas_abertas and altura > maximo:
        # O grid comprime a linha da transcrição primeiro. Reserve duas linhas
        # de fala visíveis ou preserve somente o painel que a pessoa abriu.
        espaco_falas = falas.winfo_reqheight() / escala - (altura - maximo)
        if espaco_falas < 64:
            if prioridade == "transcricao":
                alternar_ferramentas()
            else:
                alternar_transcricao()
            return
    app.geometry(f"{largura}x{min(maximo, altura)}")


def alternar():
    global ajustes_abertos
    ajustes_abertos = not ajustes_abertos
    if ajustes_abertos:
        ajustes.grid()
    else:
        ajustes.grid_remove()
    redimensionar()


def alternar_ferramentas():
    global ferramentas_abertas, ajustes_abertos
    ferramentas_abertas = not ferramentas_abertas
    if ferramentas_abertas:
        bandeja.grid()
    else:
        ajustes_abertos = False
        bandeja.grid_remove()
        ajustes.grid_remove()
    ferramentas_btn.configure(fg_color=suave if ferramentas_abertas else "transparent")
    redimensionar()


def alternar_transcricao():
    global transcricao_aberta
    transcricao_aberta = not transcricao_aberta
    if transcricao_aberta:
        painel.grid()
        falas.see("end")
    else:
        painel.grid_remove()
    app.grid_rowconfigure(3, weight=0 if transcricao_aberta else 1)
    app.grid_rowconfigure(6, weight=1 if transcricao_aberta else 0)
    transcricao_btn.configure(text="Recolher transcrição  ⌃" if transcricao_aberta else "Transcrição  ⌄")
    redimensionar(prioridade="transcricao")


def simbolo(cor):
    img = Image.new("RGBA", (96, 96))
    desenho = ImageDraw.Draw(img)
    for x, altura in zip((11, 31, 51, 71), (28, 58, 80, 41)):
        y = (96 - altura) // 2
        desenho.rounded_rectangle((x, y, x+11, y+altura), radius=6, fill=cor)
    return img


topo = linha(app)
topo.grid(row=0, column=0, sticky="ew", padx=15, pady=(9, 5))
ondas = ui.CTkImage(light_image=simbolo(acento[0]), dark_image=simbolo(acento[1]), size=(21, 21))
ui.CTkLabel(topo, text="Deixa", image=ondas, compound="left", padx=4,
            font=marca, text_color=texto).pack(side="left")
ui.CTkFrame(topo, width=1, height=19, fg_color=borda).pack(side="left", padx=9)
ferramentas_btn = botao_suave(topo, "Ferramentas", alternar_ferramentas, 81)
ferramentas_btn.configure(fg_color="transparent", text_color=muted)
ferramentas_btn.pack(side="right", padx=(5, 0))
estado_audio = ui.CTkLabel(topo, text="Iniciando", font=miuda, text_color=muted)
estado_audio.pack(side="right")
ponto = ui.CTkFrame(topo, width=6, height=6, corner_radius=3, fg_color=muted)
ponto.pack(side="right", padx=(0, 5))

bandeja = ui.CTkFrame(app, fg_color=suave, corner_radius=10)
bandeja.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 5))
barra = linha(bandeja)
barra.pack(fill="x", padx=5, pady=(4, 0))
ajustes = ui.CTkFrame(app, fg_color=card, corner_radius=9)
ajustes.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 4))


def tema(valor):
    config["tema"] = {"Claro": "light", "Escuro": "dark"}[valor]
    ui.set_appearance_mode(config["tema"])
    cores_da_transcricao()
    guardar()


temas = ui.CTkSegmentedButton(ajustes, values=["Claro", "Escuro"], command=tema,
                              fg_color=fundo, unselected_color=suave, selected_color=borda, text_color=texto,
                              selected_hover_color=hover, unselected_hover_color=hover)
temas.pack(side="left", padx=8, pady=8)
temas.set("Claro" if ui.get_appearance_mode() == "Light" else "Escuro")


def fonte(valor):
    for estilo in (corpo, rotulo, leitura, miuda):
        estilo.configure(family=valor)
    config["fonte"] = valor
    guardar()


opcoes = [f for f in dict.fromkeys([familia, "DM Sans", "DM Serif Display", "Inter", "Segoe UI", "Georgia", "Cascadia Code"])
          if f in familias] or [familia]
menu = ui.CTkOptionMenu(ajustes, values=opcoes, command=fonte, width=127, fg_color=suave,
                        button_color=suave, button_hover_color=hover, text_color=texto)
menu.pack(side="left", padx=4)
ui.CTkLabel(ajustes, text="Opacidade", font=miuda).pack(side="left", padx=4)


def opacidade(valor):
    config["alpha"] = float(valor)
    app.attributes("-alpha", float(valor))


slider = ui.CTkSlider(ajustes, from_=0.72, to=1, width=80, command=opacidade,
                      progress_color=acento, button_color=acento, button_hover_color=HOVER_ACENTO)
slider.pack(side="left", fill="x", expand=True, padx=8)
alpha = config.get("alpha", 0.97)
slider.set(alpha)
slider.bind("<ButtonRelease-1>", lambda e: guardar(), add="+")
ajustes.grid_remove()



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


seletor = ui.CTkOptionMenu(topo, values=list(projetos), command=trocar_projeto, width=169,
                           fg_color=fundo, button_color=fundo, button_hover_color=hover, text_color=muted,
                           font=corpo, dynamic_resizing=False)
seletor.set(projeto.nome)
seletor.pack(side="left")
novo_btn = botao_suave(barra, "+ Projeto", criar_projeto, 74)
novo_btn.pack(side="left", padx=2)
botao_suave(barra, "Aparência", alternar, 69).pack(side="left", padx=2)


def abrir_web():
    origem = geracao_sessao

    def usar(busca, fontes):
        if origem != geracao_sessao or ocupado:
            messagebox.showinfo("Pesquisa", "Abra a pesquisa novamente na reunião atual.", parent=app)
            return
        pedir(busca, fontes)
    ferramentas_ui.abrir_web(app, usar)


web_btn = botao_suave(barra, "Web", abrir_web, 42)
web_btn.pack(side="left")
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
memo_btn.pack(side="left", padx=1)
docs_btn = botao_suave(barra, "Arquivos", lambda: ferramentas_ui.abrir_arquivos(app, projeto), 72)
docs_btn.pack(side="left")

def abrir_perfis():
    tela = ferramentas_ui.janela(app, "Transcrição de áudio", altura=425)
    ferramentas_ui.rotulo(tela, f"Perfil solicitado nesta abertura · {perfil_atual.capitalize()}",
                          secundario=True).pack(fill="x", padx=22, pady=(0, 8))
    proximo = config.get("transcricao")
    escolha = ui.StringVar(value=proximo if proximo in ("leve", "precisa") else perfil_atual)
    modelos = linha(tela)
    modelos.pack(fill="x")
    perfis = [
        ("leve", "Leve", "Whisper Small. Usa menos memória e processamento."),
        ("precisa", "Precisa", "Whisper Large-v3-turbo. Baixa o modelo na primeira vez e usa mais memória."),
    ]
    for valor, nome, descricao in perfis:
        opcao = ui.CTkRadioButton(modelos, text=nome, value=valor, variable=escolha, font=rotulo,
                                  fg_color=acento, hover_color=HOVER_ACENTO, text_color=texto)
        opcao.pack(anchor="w", padx=22, pady=(7, 0))
        ferramentas_ui.rotulo(modelos, descricao, secundario=True).pack(fill="x", padx=(54, 22), pady=(3, 5))

    def salvar():
        anterior = config.get("transcricao")
        config["transcricao"] = escolha.get()
        try:
            guardar()
        except OSError as erro:
            if anterior is None:
                config.pop("transcricao")
            else:
                config["transcricao"] = anterior
            messagebox.showerror("Perfil de transcrição", str(erro), parent=tela)
            return
        perfil_btn.configure(text="Perfil · " + config["transcricao"].capitalize())
        tela.destroy()

    ferramentas_ui.botao(modelos, "Usar na próxima abertura", salvar, primario=True).pack(
        anchor="w", padx=22, pady=(12, 8))

    alvo = projeto
    detalhes = linha(tela)
    ferramentas_ui.rotulo(detalhes, "Nomes e siglas de " + alvo.nome).pack(anchor="w")
    ferramentas_ui.rotulo(detalhes, "Separe os termos por vírgula. Use até 180 caracteres.",
                          secundario=True).pack(anchor="w")
    entrada_termos = ui.CTkEntry(detalhes, font=corpo, height=36)
    entrada_termos.pack(fill="x", pady=5)
    entrada_termos.insert(0, memoria.vocabulario(alvo.id))
    retorno = ferramentas_ui.rotulo(detalhes, "", secundario=True)

    def aplicar_termos(event=None):
        valor = entrada_termos.get().strip()
        if len(valor) > 180:
            retorno.configure(text=f"O texto tem {len(valor)} caracteres. Reduza para 180.")
            return
        try:
            memoria.salvar_vocabulario(alvo.id, valor)
        except (ValueError, sqlite3.Error) as erro:
            messagebox.showerror("Vocabulário do projeto", str(erro), parent=tela)
            return
        if projeto.id == alvo.id:
            motor.definir_vocabulario(valor)
        retorno.configure(text="Vocabulário atualizado para as próximas falas.")

    ferramentas_ui.botao(detalhes, "Aplicar", aplicar_termos, primario=True).pack(anchor="w", pady=(4, 0))
    retorno.pack(anchor="w")
    entrada_termos.bind("<Return>", aplicar_termos)

    def alternar_termos():
        if detalhes.winfo_manager():
            detalhes.pack_forget()
            modelos.pack(fill="x", before=alternador)
            alternador.configure(text="Nomes e siglas do projeto")
        else:
            modelos.pack_forget()
            detalhes.pack(fill="x", padx=22, pady=(5, 8), before=alternador)
            alternador.configure(text="Voltar aos perfis")
            entrada_termos.focus_set()

    alternador = ferramentas_ui.botao(tela, "Nomes e siglas do projeto", alternar_termos)
    alternador.pack(anchor="w", padx=22, pady=(0, 8))
    return tela


linha_audio = linha(bandeja)
linha_audio.pack(fill="x", padx=8, pady=(0, 2))
perfil_btn = botao_suave(linha_audio, "Perfil · " + perfil_atual.capitalize(), abrir_perfis, 114)
perfil_btn.configure(fg_color=card, height=25)
perfil_btn.pack(side="right")
status = ui.CTkLabel(linha_audio, text="Preparando transcrição…", font=miuda, text_color=muted,
                     anchor="w", justify="left", wraplength=360)
status.pack(side="left", fill="x", expand=True, padx=(2, 6))
sessao_btn = botao_suave(barra, "Encerrar reunião", lambda: agendar("encerrar" if sessao_ativa else "iniciar"), 105)
sessao_btn.pack(side="right", padx=1)
bandeja.grid_remove()


def mostrar_status(valor):
    status.configure(text=valor)
    if not sessao_ativa:
        legenda, cor = "Pausado", muted
    elif valor.startswith("Ouvindo"):
        legenda, cor = "Ouvindo", acento
    elif valor.startswith(("Carregando", "Preparando Whisper", "Baixando")):
        legenda, cor = f"Carregando · {perfil_atual.capitalize()}", muted
    elif valor.startswith("Falha"):
        legenda, cor = "Falha no áudio", muted
        if not ferramentas_abertas:
            alternar_ferramentas()
    elif "perda" in valor.lower() or "atras" in valor.lower():
        legenda, cor = "Áudio instável", muted
    else:
        legenda, cor = "Preparando", muted
    estado_audio.configure(text=legenda)
    ponto.configure(fg_color=cor)


sugestao = ui.CTkFrame(app, fg_color=card, border_width=1, border_color=borda, corner_radius=15)
sugestao.grid(row=3, column=0, sticky="nsew", padx=12, pady=(0, 6))
sugestao.grid_columnconfigure(0, weight=1)
sugestao.grid_rowconfigure(2, weight=1)
rotulo_contexto = ui.CTkLabel(sugestao, text="Conversa", font=miuda, text_color=muted, height=17, anchor="w")
rotulo_contexto.grid(row=0, column=0, sticky="ew", padx=15, pady=(10, 0))
contexto_exibido = ui.CTkLabel(sugestao, text="Aguardando a primeira fala…", text_color=texto, font=corpo,
                               justify="left", anchor="w", wraplength=465, height=24)
contexto_exibido.grid(row=1, column=0, sticky="ew", padx=15, pady=(0, 9))
bloco_fala = linha(sugestao)
bloco_fala.grid(row=2, column=0, sticky="nsew", padx=15, pady=(0, 10))
traco = ui.CTkFrame(bloco_fala, width=3, height=1, corner_radius=1, fg_color=acento)
traco.pack(side="left", fill="y", pady=3, padx=(0, 9))
resposta = ui.CTkTextbox(bloco_fala, height=72, corner_radius=0, fg_color="transparent", text_color=texto,
                         font=leitura, wrap="word", state="disabled", border_spacing=0, spacing2=3)
resposta.pack(side="left", fill="both", expand=True)
bloco_fala.grid_remove()
barra_fontes = linha(sugestao)


def mostrar_contexto(rotulo, trecho):
    global contexto_atual
    contexto_atual = (rotulo, trecho)
    rotulo_contexto.configure(text=rotulo)
    resumo = " ".join(trecho.split())
    if len(resumo) > 225:
        resumo = resumo[:120].rstrip() + " … " + resumo[-90:].lstrip()
    contexto_exibido.configure(text=resumo)


def turno_alvo(historico):
    # Um "ok" ou "oi" isolado não substitui a pergunta que acabou de chegar.
    ultimo = None
    for linha in reversed(historico):
        origem, _, conteudo = linha.partition(":")
        if origem != "Chamada" or not conteudo.strip():
            continue
        conteudo = conteudo.strip()
        if ultimo is None:
            ultimo = (origem, conteudo)
        if conteudo.lower().strip(" .,!?:") not in {"ok", "tá", "tá bom", "uhum", "aham", "oi", "certo"}:
            return origem, conteudo
    if ultimo:
        return ultimo
    if historico:
        origem, _, conteudo = historico[-1].partition(":")
        return origem, conteudo.strip()
    return "", ""


def apresentar_alvo(pergunta, historico):
    if pergunta:
        mostrar_contexto("Sua pergunta" if pergunta.endswith("?") else "Seu pedido", pergunta)
        return pergunta
    origem, conteudo = turno_alvo(historico)
    if conteudo:
        if origem == "Chamada":
            legenda = "Pergunta da chamada" if "?" in conteudo else "Última fala da chamada"
        else:
            legenda = "Sua última fala"
        mostrar_contexto(legenda, conteudo)
    return conteudo


def mostrar_fontes(itens):
    fontes_atuais[:] = itens
    for widget in barra_fontes.winfo_children():
        widget.destroy()
    if not itens:
        barra_fontes.grid_remove()
        return
    barra_fontes.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 9))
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
            link = botao_suave(barra_fontes, legenda, lambda i=i: abre(i), 60)
            link.configure(text_color=acento, height=24)
            link.pack(side="left", padx=2)
    else:
        nomes = [f"{i+1}. {item['titulo'][:50]}" for i, item in enumerate(itens)]
        opcoes = ui.CTkOptionMenu(barra_fontes, values=nomes, command=lambda nome: abre(nomes.index(nome)))
        opcoes.set(f"Consultar {len(itens)} fontes")
        opcoes.pack(side="left")


base = linha(app)
base.grid(row=4, column=0, sticky="ew", padx=13, pady=(0, 1))
entrada = ui.CTkEntry(base, placeholder_text="Pergunte sobre a reunião ou o projeto…", font=corpo, height=37,
                      fg_color=suave, border_width=0, text_color=texto, placeholder_text_color=muted)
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


def atualizar_navegacao():
    if ocupado or len(sugestoes) < 2:
        navegacao.grid_remove()
        return
    posicao_resposta.configure(text=f"{indice_sugestao + 1} de {len(sugestoes)}")
    anterior_btn.configure(state="normal" if indice_sugestao > 0 else "disabled")
    proxima_btn.configure(state="normal" if indice_sugestao < len(sugestoes) - 1 else "disabled")
    navegacao.grid()


def exibir_sugestao(indice):
    global indice_sugestao
    if ocupado or not 0 <= indice < len(sugestoes):
        return
    indice_sugestao = indice
    item = sugestoes[indice]
    mostrar_contexto(item.rotulo, item.pergunta)
    escrever(resposta, item.fala, limpar=True)
    mostrar_fontes(item.fontes)
    andamento.configure(text=item.tempo)
    atualizar_navegacao()
    redimensionar()


def controles():
    atualizar_navegacao()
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
    bloco_fala.grid()
    escrever(resposta, "", limpar=True)
    mostrar_fontes([])
    redimensionar()
    agendar("perguntar", (pergunta, fontes))


def perguntar(event=None, *, usar_campo=True):
    pedir(entrada.get().strip() if usar_campo else "", [])


def consultar_com_fontes(alvo, pergunta, historico, web, contexto):
    try:
        locais = ferramentas_ui.fontes_locais(memoria, alvo, contexto, historico)
        consulta.consultar(pergunta, historico, motor.eventos, motor.encerrar, fontes=[*locais, *web])
    except Exception as erro:
        motor.eventos.put(("erro_resposta", f"Erro ao preparar a sugestão: {erro}"))


botao = ui.CTkButton(base, text="Sugerir fala", command=perguntar, fg_color=acento, text_color=sobre,
                     hover_color=HOVER_ACENTO, font=rotulo, height=37, width=109, corner_radius=10)
botao.pack(side="right")
entrada.bind("<Return>", perguntar)
rodape = linha(app)
rodape.grid(row=5, column=0, sticky="ew", padx=14, pady=(2, 5))
transcricao_btn = botao_suave(rodape, "Transcrição  ⌄", alternar_transcricao, 97)
transcricao_btn.configure(fg_color="transparent", text_color=muted, height=24)
rodape.grid_columnconfigure((0, 2), weight=1, uniform="lados")
transcricao_btn.grid(row=0, column=0, sticky="w")
navegacao = linha(rodape)
navegacao.grid(row=0, column=1)
anterior_btn = botao_suave(navegacao, "←", lambda: exibir_sugestao(indice_sugestao - 1), 30)
proxima_btn = botao_suave(navegacao, "→", lambda: exibir_sugestao(indice_sugestao + 1), 30)
posicao_resposta = ui.CTkLabel(navegacao, text="", font=miuda, text_color=muted, height=22)
anterior_btn.pack(side="left")
posicao_resposta.pack(side="left", padx=5)
proxima_btn.pack(side="left")
navegacao.grid_remove()
andamento = ui.CTkLabel(rodape, text="", font=miuda, text_color=muted, height=22)
andamento.configure(wraplength=175, justify="right")
andamento.grid(row=0, column=2, sticky="e", padx=4)
painel = ui.CTkFrame(app, fg_color=card, corner_radius=11)
painel.grid(row=6, column=0, sticky="nsew", padx=12, pady=(0, 9))
painel.grid_remove()
ui.CTkLabel(painel, text="Transcrição", font=rotulo, text_color=texto).pack(anchor="w", padx=16, pady=(10, 0))
falas = ui.CTkTextbox(painel, height=155, fg_color="transparent", text_color=texto, font=corpo, wrap="word", state="disabled")
falas.pack(fill="both", expand=True, padx=10, pady=(0, 7))


def cores_da_transcricao():
    escuro = ui.get_appearance_mode() == "Dark"
    falas.tag_config("Microfone", foreground=muted[1 if escuro else 0], spacing1=7)
    falas.tag_config("Chamada", foreground=acento[1 if escuro else 0], spacing1=7)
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
atalho = ui.CTkLabel(bandeja, text="Enter envia a pergunta", font=miuda, height=18, text_color=muted)
atalho.pack(anchor="w", padx=10, pady=(0, 4))


def limpar_reuniao():
    global geracao_sessao, indice_sugestao
    sugestoes.clear()
    indice_sugestao = -1
    atualizar_navegacao()
    geracao_sessao += 1
    motor.historico.clear()
    for campo in (resposta, falas):
        escrever(campo, "", limpar=True)
    entrada.delete(0, "end")
    andamento.configure(text="")
    mostrar_fontes([])
    bloco_fala.grid_remove()
    mostrar_contexto("Conversa", "Aguardando a primeira fala…" if sessao_ativa else "Reunião encerrada")
    redimensionar()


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
        contexto = apresentar_alvo(pergunta, historico)
        redimensionar()
        if pergunta or historico or fontes:
            threading.Thread(target=consultar_com_fontes, args=(projeto, pergunta, historico, fontes, contexto),
                             daemon=True).start()
            return
        if sugestoes:
            ocupado = False
            exibir_sugestao(indice_sugestao)
            andamento.configure(text="Aguardando a primeira fala da reunião.")
        else:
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
            mostrar_status("Reunião encerrada · captura pausada")
            revisar_pausa(ao_salvar=finalizar)
    else:
        if acao == "trocar":
            if not sessao_ativa:
                historico = list(revisao_pausada)
            projeto = dados
            motor.definir_vocabulario(memoria.vocabulario(projeto.id))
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
        mostrar_status(audio_status if sessao_ativa else "Reunião encerrada · captura pausada")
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
    global primeiro_texto, ocupado, audio_status, indice_sugestao
    trechos = []
    while not motor.encerrar.is_set():
        try:
            tipo, valor = motor.eventos.get_nowait()
        except queue.Empty:
            break
        if tipo == "fala" and sessao_ativa:
            motor.historico.append(valor)
            adicionar_fala(valor)
            if not ocupado and not bloco_fala.winfo_manager():
                apresentar_alvo("", motor.historico)
                redimensionar()
        elif tipo == "status":
            audio_status = valor
            if sessao_ativa:
                mostrar_status(valor)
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
            redimensionar()
        elif tipo == "resposta_fim":
            # Os últimos tokens podem chegar na mesma atualização que o fim do fluxo.
            if trechos:
                escrever(resposta, "".join(trechos))
                trechos.clear()
            sugestoes.append(Sugestao(*contexto_atual, resposta.get("1.0", "end-1c"),
                                      tuple(fontes_atuais), andamento.cget("text")))
            indice_sugestao = len(sugestoes) - 1
            ocupado = False
            controles()
        elif tipo == "erro_resposta":
            trechos.clear()
            ocupado = False
            if sugestoes:
                exibir_sugestao(indice_sugestao)
                andamento.configure(text=f"Falha na nova consulta. {valor}")
            else:
                escrever(resposta, valor, limpar=True)
                andamento.configure(text="Falha na consulta")
            controles()
            redimensionar()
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
motor.definir_vocabulario(memoria.vocabulario(projeto.id))
threading.Thread(target=motor.acompanhar, args=(perfil_atual,), daemon=True).start()
threading.Thread(target=consulta.aquecer, daemon=True).start()
if sys.platform == "win32":
    threading.Thread(target=ouvir_atalho, daemon=True).start()
app.after(20, redimensionar)
atualizar()
aparecer()
app.mainloop()
