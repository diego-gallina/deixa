# Deixa

Assistente local para reuniões em português no Windows. O painel flutuante acompanha o microfone e a saída padrão do Windows, transcreve com Whisper Small e consulta o Qwen3 8B pelo Ollama. A transcrição fica na memória durante a sessão. O menu Aparência ajusta tema, fonte e opacidade.

## Instalação

Instale Python 3.11 e Ollama para Windows. Abra o PowerShell na pasta do projeto e execute:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ollama pull qwen3:8b
.\.venv\Scripts\python.exe painel.py
```

O Whisper baixa o modelo na primeira abertura. Combine a transcrição com os participantes antes de abrir o painel. Use a mesma saída de áudio no Windows e no aplicativo da chamada. Clique em Sugerir fala após a primeira transcrição ou faça uma pergunta e aperte Enter. Feche a janela para encerrar.

## Referências de produto

- [Meetily](https://github.com/Zackriya-Solutions/meetily) (MIT). Referência para captura simultânea e resumos locais. Próximo experimento: comparar a captura com fone e com caixas de som para medir duplicação de falas.
- [Cheating Daddy](https://github.com/sohzm/cheating-daddy) (GPL-3.0). Referência de interação com painel e atalhos durante chamadas. Próximo experimento: atalho global configurável para pedir uma sugestão sem sair da reunião.

Implementação própria. Este protótipo usa blocos de cinco segundos por canal e consulta os últimos 8.000 caracteres. Pode cortar palavras entre blocos.
