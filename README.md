# Deixa

Assistente de reunião em português para Windows. O Deixa ouve seu microfone e o áudio da chamada, transcreve com Whisper e usa o Qwen3 8B para sugerir uma fala curta. O áudio e a consulta são processados no PC. Você escolhe o projeto antes da conversa e revisa quais acordos devem ficar disponíveis em reuniões futuras.

![Deixa em uma reunião fictícia, com a sugestão de fala e uma citação da proposta](docs/painel-escuro.png)

[Ver o modo claro com a transcrição aberta](docs/painel-claro.png)

## Abrir no Windows

1. Instale o Python 3.11 x64 (com o inicializador `py`) e o Ollama para Windows. Se você já usava a versão anterior, pode aproveitar os dois.
2. Abra o Ollama e rode `ollama pull qwen3:8b` no PowerShell. O comando reutiliza o modelo quando ele já está instalado.
3. [Baixe o ZIP para Windows](https://github.com/diego-gallina/deixa/archive/refs/tags/v0.4.1.zip), extraia em uma pasta e abra **Abrir Deixa.cmd**. Na primeira execução, ele prepara o ambiente Python e o Whisper baixa o modelo multilíngue. Para atualizar, você também pode extrair os arquivos na pasta de uma instalação anterior.
4. Antes de abrir o painel numa reunião, combine a transcrição com os participantes. O Deixa começa a ouvir quando o modelo e os dispositivos estão prontos. Confira os nomes dos dispositivos no painel e selecione a mesma saída no aplicativo da chamada. Com fones é mais fácil evitar que o microfone capte a voz remota pela segunda vez.

Para iniciar manualmente, abra o PowerShell na pasta do projeto e execute:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe painel.py
```

## Usar durante uma conversa

O painel abre em modo compacto. A pergunta ou fala da chamada aparece junto da sugestão, e as fontes citadas ficam logo abaixo. Abra **Transcrição** para ver as falas completas. Em **Ferramentas**, você encontra os recursos do projeto e as opções de aparência.

- Depois da pergunta, aperte **Ctrl + Alt + Espaço** ou **Sugerir fala**. O Deixa inclui o áudio já capturado até o pedido e mostra o texto conforme o Qwen escreve. Você pode continuar com a janela da reunião em foco.
- A partir da segunda sugestão, use **←** e **→** no rodapé. O contador mostra a posição na reunião. Cada sugestão traz a pergunta e as fontes originais. Esse histórico fica na memória até você encerrar ou trocar a reunião.
- Para fazer uma pergunta específica, digite no campo do painel e aperte **Enter**. A sugestão leva em conta os turnos recentes e procura trechos anteriores sobre o assunto.
- O microfone e a chamada aparecem em canais separados. “Chamada” reúne as pessoas ouvidas pela saída de áudio. Confira nomes, números e acordos na transcrição ao usar a sugestão.
- O menu **Aparência** permite escolher tema, fonte e opacidade. Feche a janela para encerrar a sessão.

## Usar contexto de um projeto

1. Em **+ Projeto**, crie o projeto do cliente. O seletor define quais arquivos e memórias podem ser usados nas respostas.
2. Abra **Arquivos**. Arraste uma proposta ou selecione os arquivos. O Deixa indexa PDFs com texto, DOCX, XLSX, CSV, TXT e Markdown no PC. Reimportar o mesmo nome atualiza o índice desse projeto. PDFs escaneados precisam de OCR prévio. O leitor de planilhas usa os valores salvos no arquivo.
3. Pergunte, por exemplo, “O suporte está incluído na proposta?”. Clique na fonte abaixo da fala sugerida para conferir o trecho e a localização no documento. Também dá para perguntar sobre o projeto antes de alguém começar a falar.
4. Em **Encerrar reunião**, a captura pausa e o Qwen propõe decisões, responsáveis e pendências. Confira o trecho original, edite o texto e marque os itens a guardar. Se um novo acordo mudar o anterior, selecione **Atualizar** no item antes de salvar. Só os itens confirmados e os respectivos trechos vão para a memória. Eles ficam disponíveis quando você selecionar o projeto de novo.
5. Em **Web**, escreva a consulta que deseja enviar ao buscador e clique em **Pesquisar**. Examine os títulos, links e trechos, depois clique em **Usar estes resultados na resposta**. A busca usa Bing ou Brave Search e depende de conexão. O Qwen recebe os trechos dos resultados para escrever a resposta localmente.

O índice e a memória ficam em bancos SQLite no diretório `%LOCALAPPDATA%\Deixa`. A captura integral da reunião fica na memória durante a sessão. As fontes tipográficas DM Sans e DM Serif Display acompanham o projeto com suas licenças na pasta `fontes`.

## Experimentar no seu PC

Reproduza pelo fone uma gravação com a frase “A apresentação é quinta às nove. O financeiro ainda não passou o horário do arquivo”. Pergunte no painel “Até que horas o arquivo chega?”. Uma resposta adequada seria “Ainda preciso confirmar esse horário com o financeiro.” Depois acrescente “Acabaram de confirmar que chega às oito” e pergunte de novo. O segundo pedido testa se o assistente incorporou a atualização.

## Como a resposta é preparada

O WebRTC VAD identifica voz em quadros de 20 ms. O Deixa preserva o início da fala, aguarda 700 ms de pausa para preservar o contexto da frase e limita a duração de um trecho contínuo a 15 segundos. O Whisper Small roda em INT8 na CPU, com busca de três alternativas. O Ollama pode usar a GPU para o Qwen enquanto a captura continua. O botão inclui a transcrição pendente dos dois canais antes de iniciar a resposta.

O Qwen é pré-carregado na abertura. O painel mede o tempo do pedido até as primeiras palavras visíveis. A sugestão usa português falado, em uma ou duas frases, e o modelo recebe instruções para respeitar correções e diferenciar prazos confirmados de estimativas.

## Referências

Adotamos a captura local do microfone e da chamada como no [Meetily](https://github.com/Zackriya-Solutions/meetily) e a interação por painel e atalhos durante a conversa como no [Cheating Daddy](https://github.com/sohzm/cheating-daddy). O código que conecta captura, interface e sugestões neste repositório é próprio.
