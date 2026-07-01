# Watch Video

🇺🇸 [English version](README.en.md)

Analisador de vídeo cloud-first: gera transcrição + frames sincronizados numa
timeline em markdown, a partir de uma URL (YouTube, Vimeo, X/Twitter, TikTok
e qualquer outro site suportado pelo yt-dlp) ou de um arquivo local. Funciona
como skill de Claude Code/Cowork ou como script de linha de comando
independente.

## Por que isso existe

A maior barreira pra ferramentas de vídeo é a instalação: ffmpeg fora do PATH
no Windows, dependência de GPU, modelo local pesado. Esta skill resolve isso
de raiz:

- **Transcrição** roda na nuvem via [Groq Whisper API](https://console.groq.com)
  (free tier: 2.000 requisições/dia, sem cartão de crédito).
- **Extração de áudio** usa `imageio-ffmpeg`, que já vem com o binário do
  ffmpeg embutido no próprio pacote pip — zero configuração de PATH, zero
  download em runtime.
- **Extração de frames** usa OpenCV puro (decodificação leve de CPU, sem GPU).

Resultado: `pip install` uma vez, exporta uma chave de API gratuita, e a partir
daí funciona como se fosse um app instalado — sem tocar em nenhuma dependência
de sistema.

## Instalação

```bash
git clone <url-deste-repo>
cd watch-video
pip install -r scripts/requirements.txt
```

Crie uma chave gratuita em [console.groq.com](https://console.groq.com)
(sem cartão de crédito) e exporte:

```bash
export GROQ_API_KEY="sua_chave_aqui"
```

No Windows (PowerShell):

```powershell
$env:GROQ_API_KEY = "sua_chave_aqui"
```

## Uso

```bash
python scripts/watch_video.py "https://youtube.com/watch?v=..."
python scripts/watch_video.py "/caminho/para/video_local.mp4"
```

### Opções

| Flag | Default | Descrição |
|---|---|---|
| `--max-frames N` | 24 | Quantos frames extrair pra timeline |
| `--model` | `whisper-large-v3-turbo` | Ou `whisper-large-v3` pra mais precisão |
| `--quality` | `lowest` | `lowest` (mais rápido, suficiente pra transcrição), `balanced` ou `best` — use as duas últimas se for analisar detalhe visual fino nos frames (texto na tela, UI). Só afeta download de URL; arquivo local mantém a qualidade original. |
| `--workspace PATH` | `./video_workspace` | Onde salvar a saída |
| `--keep-workspace` | desligado | Não limpa execuções anteriores antes de começar |

### Saída

```
video_workspace/
├── video_report.md   # transcrição + timeline com frames
├── audio.ogg          # áudio comprimido enviado pra transcrição
└── frames/            # frames extraídos, nomeados por ordem
```

O relatório (`video_report.md`) traz uma tabela com timestamp, frame
correspondente e o trecho falado naquele momento. Se o vídeo não tiver áudio
(ou a transcrição falhar), o relatório sai só com a tabela de frames — sem
quebrar.

## Como skill de Claude Code / Cowork

Copie esta pasta inteira para o diretório de skills do seu ambiente (ou faça
upload do `.skill` empacotado). O arquivo `SKILL.md` ensina o Claude quando e
como chamar o script — não precisa instruir manualmente a cada uso.

## Limites conhecidos

- **Tamanho de áudio:** o free tier da Groq aceita até 25MB por upload
  direto. O script comprime o áudio (16kHz mono, ~32kbps) e recomprime em
  bitrate menor se necessário — mas vídeos de várias horas ainda podem passar
  do limite. Chunking (dividir o áudio em partes) não está implementado
  nesta versão.
- **Vídeos privados/removidos:** falham com mensagem clara via yt-dlp, sem
  travar o script.
- **Sem GPU em nenhuma etapa** — não compete com workloads de GPU (geração
  de imagem/vídeo local, fine-tuning, etc.) rodando na mesma máquina.

## Licença

Este projeto está sob licença MIT — veja [LICENSE](LICENSE).
