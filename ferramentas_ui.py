"""Diálogos do painel. A rede só recebe a pesquisa escrita e enviada na janela Web."""
import queue
import sqlite3
import threading
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import TclError, filedialog, messagebox
from urllib.parse import urlsplit

import customtkinter as ui

import consulta
import documentos
import web_deixa

from tema import ACENTO, BORDA, CAMADA, CARD, FUNDO, HOVER, HOVER_ACENTO, INVERSO, SECUNDARIO, TEXTO


def fonte(tamanho, peso="normal"):
    return ui.CTkFont(family="DM Sans", size=tamanho, weight=peso)


def rotulo(pai, texto, *, grande=False, secundario=False):
    return ui.CTkLabel(pai, text=texto, anchor="w", justify="left",
                       wraplength=490, font=fonte(25 if grande else 14, "bold" if grande else "normal"),
                       text_color=SECUNDARIO if secundario else TEXTO)


def botao(pai, nome, acao, primario=False):
    return ui.CTkButton(pai, text=nome, command=acao, width=82, height=34, corner_radius=9,
                        font=fonte(14, "bold"), fg_color=ACENTO if primario else CAMADA,
                        text_color=INVERSO if primario else TEXTO,
                        hover_color=HOVER_ACENTO if primario else HOVER)


def menu_opcoes(pai, variavel, valores):
    return ui.CTkOptionMenu(pai, variable=variavel, values=valores, font=fonte(13),
                            fg_color=CAMADA, text_color=TEXTO, button_color=CAMADA,
                            button_hover_color=HOVER, dropdown_fg_color=CARD,
                            dropdown_text_color=TEXTO, dropdown_hover_color=HOVER)


def janela(pai, titulo, altura=490):
    tela = ui.CTkToplevel(pai, fg_color=FUNDO)
    tela.title(titulo + " · Deixa")
    tela.transient(pai)
    tela.geometry(f"560x{min(altura, max(440, pai.winfo_screenheight()-90))}")
    tela.minsize(485, 410)
    tela.after(120, lambda: tela.grab_set() if tela.winfo_viewable() else None)
    tela.bind("<Escape>", lambda _e: tela.destroy())
    rotulo(tela, titulo, grande=True).pack(anchor="w", padx=22, pady=(17, 8))
    return tela


def executar(tela, trabalho, concluir, falhou):
    """Encaminha resultados ao Tk na thread principal e ignora janelas fechadas."""
    fila = queue.SimpleQueue()

    def rodar():
        try:
            fila.put((True, trabalho()))
        except Exception as erro:
            fila.put((False, str(erro)))

    def verificar():
        try:
            ok, resultado = fila.get_nowait()
        except queue.Empty:
            tela.after(70, verificar)
            return
        (concluir if ok else falhou)(resultado)

    threading.Thread(target=rodar, daemon=True).start()
    tela.after(70, verificar)


def fontes_locais(memoria, projeto, pergunta, historico):
    assunto = pergunta.strip() or next((s.partition(":")[2] for s in reversed(historico)
                                        if s.startswith("Chamada:")), " ".join(historico[-2:]))
    lembrancas = memoria.buscar(projeto.id, assunto, limite=4)
    fontes = [{"id": f"M{i.id}", "titulo": f"{i.titulo_reuniao} · {i.tipo}",
               "texto": f"{i.texto}\nTrecho da reunião: {i.trecho}",
               "origem": "Memória", "fala_original": i.trecho} for i in lembrancas]
    for n, trecho in enumerate(documentos.buscar(str(projeto.id), assunto, limite=4), start=1):
        fontes.append({"id": f"A{n}", "titulo": f"{trecho['fonte']} · {trecho['local']}",
                       "texto": trecho["texto"], "origem": "Arquivo"})
    return fontes


def ver_fonte(pai, referencia):
    tela = janela(pai, referencia.get("origem", "Fonte"), 430)
    rotulo(tela, referencia["titulo"]).pack(fill="x", padx=22, pady=4)
    caixa = ui.CTkTextbox(tela, font=fonte(16), fg_color=CARD, text_color=TEXTO, wrap="word")
    caixa.pack(fill="both", expand=True, padx=22, pady=12)
    trecho = referencia.get("trecho") or referencia["texto"]
    caixa.insert("1.0", trecho)
    original = referencia.get("fala_original")
    if original and original not in trecho:
        caixa.insert("end", "\n\nFala da reunião\n" + original)
    caixa.configure(state="disabled")
    url = referencia.get("url", "")
    if urlsplit(url).scheme in {"https", "http"} and urlsplit(url).hostname:
        botao(tela, "Abrir página", lambda: webbrowser.open(url)).pack(pady=(0, 12))
    return tela


def abrir_arquivos(pai, projeto):
    tela = janela(pai, "Arquivos do projeto")
    rotulo(tela, projeto.nome, secundario=True).pack(fill="x", padx=22)
    lista = ui.CTkScrollableFrame(tela, fg_color=CARD)
    lista.pack(fill="both", expand=True, padx=22, pady=10)
    aviso = rotulo(tela, "")
    aviso.pack(fill="x", padx=22)
    ocupado = False

    def atualizar():
        for filho in lista.winfo_children():
            filho.destroy()
        nomes = documentos.listar(str(projeto.id))
        if not nomes:
            rotulo(lista, "Os arquivos que você adicionar ficam disponíveis neste projeto.",
                   secundario=True).pack(padx=12, pady=12, anchor="w")
        for nome in nomes:
            linha = ui.CTkFrame(lista, fg_color="transparent")
            linha.pack(fill="x", pady=3)
            botao(linha, "Remover", lambda n=nome: remover(n)).pack(side="right")
            rotulo(linha, nome).pack(side="left", fill="x", expand=True, padx=8)

    def remover(nome):
        if not ocupado and messagebox.askyesno("Remover do projeto", nome, parent=tela):
            documentos.remover(str(projeto.id), nome)
            atualizar()

    def importar(caminhos):
        nonlocal ocupado
        if ocupado or not caminhos:
            return
        ocupado = True
        adicionar.configure(state="disabled")
        aviso.configure(text="Lendo os arquivos…")

        def trabalho():
            falhas = []
            for caminho in caminhos:
                try:
                    documentos.importar(str(projeto.id), caminho)
                except Exception as erro:
                    falhas.append(f"{Path(caminho).name}: {erro}")
            return "\n".join(falhas) or "Pronto para consultar."

        def fim(mensagem):
            nonlocal ocupado
            ocupado = False
            aviso.configure(text=mensagem)
            adicionar.configure(state="normal")
            atualizar()
        executar(tela, trabalho, fim, fim)

    adicionar = botao(tela, "Adicionar arquivos…", lambda: importar(filedialog.askopenfilenames(
        parent=tela, filetypes=[("Documentos", "*.pdf *.docx *.xlsx *.txt *.md *.csv")])), True)
    adicionar.pack(anchor="w", padx=22, pady=(8, 15))
    # O seletor continua disponível em instalações sem suporte nativo a arrastar.
    try:
        from tkinterdnd2 import DND_FILES, TkinterDnD
        TkinterDnD._require(tela)
        tela.drop_target_register(DND_FILES)
        tela.dnd_bind("<<Drop>>", lambda e: importar(tela.tk.splitlist(e.data)))
        aviso.configure(text="Arraste arquivos aqui ou use o botão abaixo.")
    except (ImportError, RuntimeError, TclError):
        pass
    atualizar()
    return tela


def abrir_web(pai, ao_usar):
    tela = janela(pai, "Pesquisar na web", 570)
    rotulo(tela, "Só os termos abaixo serão enviados ao Bing ou, se ele estiver indisponível, ao Brave Search.", secundario=True).pack(
        fill="x", padx=22, pady=(0, 8))
    linha = ui.CTkFrame(tela, fg_color="transparent")
    linha.pack(fill="x", padx=22)
    entrada = ui.CTkEntry(linha, font=fonte(16), height=38, fg_color=CARD, border_color=BORDA, text_color=TEXTO,
                          placeholder_text_color=SECUNDARIO, placeholder_text="O que você quer pesquisar?")
    entrada.pack(side="left", fill="x", expand=True, padx=(0, 8))
    aviso = rotulo(tela, "")
    aviso.pack(fill="x", padx=22, pady=(6, 0))
    lista = ui.CTkScrollableFrame(tela, fg_color=CARD)
    lista.pack(fill="both", expand=True, padx=22, pady=(6, 10))
    resultados = []
    busca_feita = ""

    def pesquisar(event=None):
        nonlocal busca_feita
        consulta_web = entrada.get().strip()
        if not consulta_web or pesquisar_btn.cget("state") == "disabled":
            return
        busca_feita = consulta_web
        resultados.clear()
        for filho in lista.winfo_children():
            filho.destroy()
        usar.configure(state="disabled")
        pesquisar_btn.configure(state="disabled")
        entrada.configure(state="disabled")
        aviso.configure(text="Buscando…")

        def fim(itens):
            entrada.configure(state="normal")
            pesquisar_btn.configure(state="normal")
            for i, item in enumerate(itens, start=1):
                fonte_web = {"id": f"W{i}", "titulo": item["titulo"], "texto": item["trecho"],
                             "url": item["url"], "origem": "Web"}
                resultados.append(fonte_web)
                rotulo(lista, item["titulo"]).pack(fill="x", padx=8, pady=(8, 0))
                rotulo(lista, item["url"], secundario=True).pack(fill="x", padx=8)
                rotulo(lista, item["trecho"]).pack(fill="x", padx=8, pady=(0, 8))
            aviso.configure(text="Resultados para “" + consulta_web + "”" if itens else "Nenhum resultado encontrado.")
            usar.configure(state="normal" if itens else "disabled")

        def erro(mensagem):
            fim([])
            aviso.configure(text=mensagem)
        executar(tela, lambda: web_deixa.buscar(consulta_web), fim, erro)

    def confirmar():
        tela.destroy()
        ao_usar(busca_feita, list(resultados))

    pesquisar_btn = botao(linha, "Pesquisar", pesquisar, True)
    pesquisar_btn.pack(side="right")
    usar = botao(tela, "Usar estes resultados na resposta", confirmar, True)
    usar.configure(state="disabled")
    usar.pack(anchor="w", padx=22, pady=(0, 16))
    entrada.bind("<Return>", pesquisar)
    entrada.focus_set()
    return tela


def abrir_memoria(pai, memoria, projeto, historico, ao_salvar=None):
    """Revisa um retrato imutável da reunião; só o botão Salvar escreve no banco."""
    historico = tuple(historico)
    tela = janela(pai, "Memória do projeto", 700)
    rotulo(tela, projeto.nome, secundario=True).pack(fill="x", padx=22)
    chave = uuid.uuid4().hex
    existentes = memoria.itens(projeto.id)
    opcoes = {"Criar um item": None}
    opcoes.update({f"Atualizar #{i.id} · {i.texto[:43]}": i.id for i in existentes})
    campos = []
    parar = threading.Event()
    tela.bind("<Destroy>", lambda e: parar.set() if e.widget == tela else None, add="+")
    if historico:
        titulo = ui.CTkEntry(tela, font=fonte(15), fg_color=CARD, text_color=TEXTO, border_color=BORDA)
        titulo.pack(fill="x", padx=22, pady=6)
        titulo.insert(0, datetime.now().strftime("Reunião de %d/%m/%Y às %Hh%M"))
    lista = ui.CTkScrollableFrame(tela, fg_color=FUNDO)
    lista.pack(fill="both", expand=True, padx=16, pady=6)
    aviso = rotulo(tela, "")
    aviso.pack(fill="x", padx=22)
    acoes = ui.CTkFrame(tela, fg_color="transparent")
    acoes.pack(fill="x", padx=22, pady=(4, 14))

    def desenhar(itens):
        for item in itens:
            cartao = ui.CTkFrame(lista, fg_color=CARD, corner_radius=12)
            cartao.pack(fill="x", pady=5)
            marcar = ui.CTkCheckBox(cartao, text=item["tipo"].capitalize(), font=fonte(14, "bold"),
                                    fg_color=ACENTO, text_color=TEXTO, border_color=SECUNDARIO,
                                    hover_color=HOVER_ACENTO, checkmark_color=INVERSO)
            marcar.select()
            marcar.pack(anchor="w", padx=10, pady=(10, 4))
            texto = ui.CTkTextbox(cartao, height=60, font=fonte(15), fg_color=FUNDO, text_color=TEXTO, wrap="word")
            responsavel = item.get("responsavel", "")
            conteudo = item["texto"]
            if responsavel and responsavel.casefold() not in conteudo.casefold():
                conteudo += f" · Responsável: {responsavel}"
            texto.insert("1.0", conteudo)
            texto.pack(fill="x", padx=10, pady=3)
            rotulo(cartao, f'Turno {item["turno"]} · “{item["trecho"]}”',
                   secundario=True).pack(fill="x", padx=12, pady=3)
            destino = ui.StringVar(value="Criar um item")
            if existentes:
                menu_opcoes(cartao, destino, list(opcoes)).pack(
                    anchor="w", padx=10, pady=(4, 10))
            campos.append((marcar, texto, destino, item))
        if campos:
            salvar.configure(state="normal")

    def gravar():
        selecionados = [dict(tipo=item["tipo"], texto=texto.get("1.0", "end-1c").strip(),
                             trecho=item["trecho"], substitui_id=opcoes[destino.get()])
                        for marcar, texto, destino, item in campos if marcar.get()]
        try:
            memoria.salvar_revisao(projeto.id, titulo.get(), selecionados, chave=chave)
        except (ValueError, OSError, sqlite3.Error) as erro:
            aviso.configure(text=str(erro))
            return
        tela.destroy()
        if ao_salvar:
            ao_salvar()

    def mostrar_salvos():
        for item in existentes:
            cartao = ui.CTkFrame(lista, fg_color=CARD)
            cartao.pack(fill="x", pady=4)
            rotulo(cartao, item.tipo.capitalize() + " · " + item.texto).pack(fill="x", padx=12, pady=(7, 2))
            rotulo(cartao, item.titulo_reuniao + " · “" + item.trecho + "”",
                   secundario=True).pack(fill="x", padx=12, pady=(0, 7))

    if historico:
        salvar = botao(acoes, "Salvar selecionados", gravar, True)
        salvar.configure(state="disabled")
        salvar.pack(side="right")

        def manual():
            dialogo = janela(tela, "Escolher uma fala", 390)
            # Identificadores únicos preservam o turno mesmo com textos repetidos.
            opcoes_turno = {f"{i} · {s[:55]}": (i, s) for i, s in enumerate(historico, 1)}
            indice = ui.StringVar(value=next(reversed(opcoes_turno)))
            menu_opcoes(dialogo, indice, list(opcoes_turno)).pack(fill="x", padx=22, pady=10)
            tipo = ui.StringVar(value="decisão")
            ui.CTkSegmentedButton(dialogo, variable=tipo, values=["decisão", "responsável", "pendência"],
                                  fg_color=CAMADA, selected_color=BORDA, selected_hover_color=HOVER,
                                  unselected_color=CARD, unselected_hover_color=HOVER,
                                  text_color=TEXTO, font=fonte(14)).pack(pady=8)
            def incluir():
                n, turno = opcoes_turno[indice.get()]
                desenhar([dict(tipo=tipo.get(), texto=turno.partition(":")[2].strip() or turno,
                               turno=n, trecho=turno)])
                dialogo.destroy()
                tela.grab_set()
            botao(dialogo, "Adicionar à revisão", incluir, True).pack(pady=10)

        botao(acoes, "Escolher fala…", manual).pack(side="left")
        def pronto(itens):
            desenhar(itens)
            aviso.configure(text="Revise o texto e selecione o que deseja salvar." if itens
                            else "Nenhum acordo identificado. Você pode escolher uma fala.")
            mostrar_salvos()
        def falhou(mensagem):
            aviso.configure(text="Extração indisponível. Escolha uma fala para revisar manualmente. " + mensagem[:140])
            mostrar_salvos()
        aviso.configure(text="Lendo a reunião para propor itens…")
        executar(tela, lambda: consulta.propor_memoria(historico, encerrar=parar), pronto, falhou)
    else:
        mostrar_salvos()
        aviso.configure(text="" if existentes else "Depois da reunião, revise as decisões para guardá-las aqui.")
    return tela
