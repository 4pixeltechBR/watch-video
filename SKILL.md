---
name: watch-video
description: >
  Analisa qualquer vídeo (URL — YouTube, Vimeo, X/Twitter, TikTok e outros
  sites suportados por yt-dlp — ou arquivo local) e gera um relatório
  markdown com transcrição + frames sincronizados numa timeline. Cloud-first:
  transcrição via Groq Whisper API, sem modelo local, sem GPU, sem ffmpeg no
  PATH do sistema (binário embarcado via imageio-ffmpeg). Ative sempre que o
  usuário pedir pra analisar, resumir, transcrever ou extrair conteúdo de um
  vídeo, mencionar "assistir vídeo", enviar um link de vídeo pedindo análise,
  ou pedir uma timeline com imagens sincronizadas à fala de um vídeo.
---

# Watch Video — Analisador de Vídeo Cloud-First

Transcreve e extrai frames de qualquer vídeo (URL ou arquivo local) sem
depender de GPU, modelo local ou ffmpeg instalado no sistema. A transcrição
roda inteira na nuvem (Groq Whisper); o único processamento local é leve —
decodificação de frames via OpenCV, reencode de áudio via ffmpeg embarcado —
e não compete com workloads de GPU rodando na mesma máquina.

O download de URL usa yt-dlp por baixo, então não é exclusivo de YouTube:
qualquer site suportado pelo yt-dlp funciona sem mudança nenhuma.

Toda a lógica está em `scripts/watch_video.py`. Este arquivo só orienta
quando e como chamá-lo — não duplique a lógica do script aqui.

## Quando usar

Sempre que o usuário:
- pedir para analisar, resumir ou "assistir" um vídeo (link ou arquivo local)
- quiser uma transcrição sincronizada com imagens do próprio vídeo
- mencionar curadoria ou pesquisa de conteúdo de vídeo

## Setup (uma vez só por máquina)

```bash
pip install -r scripts/requirements.txt
export GROQ_API_KEY="sua_chave"   # grátis em console.groq.com, sem cartão
```

Antes de rodar, confirme que `GROQ_API_KEY` está definida. Se não estiver,
oriente o usuário a criar uma conta gratuita em console.groq.com — leva menos
de 2 minutos, sem cartão de crédito.

## Como rodar

```bash
python scripts/watch_video.py "<url_ou_caminho>" [opções]
```

| Flag | Default | Uso |
|---|---|---|
| `--max-frames N` | 24 | Quantos frames extrair da timeline |
| `--model` | whisper-large-v3-turbo | Trocar por `whisper-large-v3` pra mais precisão |
| `--quality` | lowest | `lowest` (mais rápido), `balanced` ou `best` — use as duas últimas pra ler detalhe visual fino nos frames (texto na tela, UI). Só afeta download de URL. |
| `--workspace PATH` | ./video_workspace | Onde salvar a saída |
| `--keep-workspace` | desligado | Não limpa execuções anteriores antes de começar |

O relatório final fica em `<workspace>/video_report.md`, com os frames em
`<workspace>/frames/`. Leia o relatório e responda ao usuário com o que
encontrou — não jogue o markdown bruto sem comentar o conteúdo.

## Limites conhecidos

- Free tier da Groq aceita até 25MB de áudio por upload direto. O script já
  comprime (16kHz mono opus) e recomprime em bitrate menor se passar do
  limite — mas vídeo de várias horas ainda pode passar. Chunking não está
  implementado nesta versão; se isso acontecer, o script avisa com clareza
  em vez de falhar silencioso.
- Download via yt-dlp depende da disponibilidade pública da página (vídeo
  privado, removido ou com restrição de idade falha com mensagem clara).
- Vídeo sem faixa de áudio não é erro — o relatório sai só com frames.

## Troubleshooting

| Erro | Causa | Ação |
|---|---|---|
| `GROQ_API_KEY não encontrada` | variável não exportada | `export GROQ_API_KEY=...` |
| `GROQ_API_KEY inválida` | chave errada ou expirada | gerar nova em console.groq.com |
| `Limite de uso da Groq atingido` | free tier (2000 req/dia) | esperar reset diário ou usar outra chave |
| `Não consegui baixar o vídeo` | URL inválida, privada ou removida | confirmar que o link abre num navegador |
