#!/usr/bin/env python3
"""
watch_video.py — Analisador de vídeo cloud-first.

Pipeline: baixa (yt-dlp) ou localiza vídeo local -> extrai áudio comprimido
(ffmpeg embarcado via imageio-ffmpeg, sem depender de PATH do sistema) ->
transcreve via Groq Whisper API -> extrai frames amostrados por tempo real
(robusto a frame rate variável) -> gera relatório markdown com timeline
áudio + visual.

Zero dependência de GPU/CPU pesada local: a transcrição roda na nuvem (Groq).
O único processamento local é decodificação leve de frames e reencode de
áudio — ambos CPU trivial, sem tocar GPU/VRAM.

Suporte a URL não é exclusivo de YouTube: qualquer site suportado pelo
yt-dlp (Vimeo, X/Twitter, TikTok, etc.) funciona sem mudança de código —
o download depende só do extractor do yt-dlp pra aquele domínio.

Setup (uma vez só, depois funciona como app instalado):
    pip install yt-dlp opencv-python-headless groq imageio-ffmpeg
    export GROQ_API_KEY="sua_chave_aqui"   # console.groq.com, gratuito, sem cartão

Uso:
    python watch_video.py "https://youtube.com/watch?v=..."
    python watch_video.py "/caminho/para/video_local.mp4"
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

MISSING = []
try:
    import cv2
except ImportError:
    MISSING.append("opencv-python-headless")
try:
    import yt_dlp
except ImportError:
    MISSING.append("yt-dlp")
try:
    import imageio_ffmpeg
except ImportError:
    MISSING.append("imageio-ffmpeg")
try:
    import groq
except ImportError:
    MISSING.append("groq")

if MISSING:
    print(f"[ERRO] Dependências faltando: {', '.join(MISSING)}")
    print(f"Instale com: pip install {' '.join(MISSING)}")
    sys.exit(1)

FFMPEG_BIN = imageio_ffmpeg.get_ffmpeg_exe()
DURATION_RE = re.compile(r"Duration:\s*(\d{2}):(\d{2}):(\d{2}\.\d{2})")
GROQ_MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # limite do free tier da Groq pra upload direto
SAFETY_MARGIN_BYTES = 24 * 1024 * 1024

# Formatos de download pro yt-dlp. "lowest" é o default histórico — rápido e
# suficiente pra transcrição, já que o áudio não depende de resolução de
# vídeo. "balanced"/"best" existem pra quem precisa ler detalhe visual fino
# nos frames (texto na tela, elementos de UI) e está disposto a pagar o
# custo extra de tempo/banda do download.
QUALITY_FORMATS = {
    "lowest": "worst[ext=mp4]/worst",
    "balanced": "best[height<=480][ext=mp4]/best[height<=480]",
    "best": "best[ext=mp4]/best",
}


def acquire_video(target: str, workspace: Path, quality: str = "lowest") -> tuple[Path, str]:
    """Garante um arquivo de vídeo local, via download (URL) ou caminho direto.

    Uma ÚNICA chamada ao yt-dlp pegando vídeo+áudio combinados na qualidade
    escolhida. Isso substitui o approach de duas configurações separadas
    (uma pra áudio, outra pra vídeo) mutando o mesmo objeto YoutubeDL —
    fonte de bug, porque o seletor de formato já foi compilado no __init__
    com os params antigos. Uma chamada, um arquivo, mesmo pipeline de
    extração depois, seja a fonte local ou remota.

    `quality` só importa pra URLs — arquivo local já está na qualidade
    original, não passa por nenhum seletor de formato.
    """
    is_url = target.startswith("http://") or target.startswith("https://")

    if not is_url:
        path = Path(target).expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {path}")
        return path, path.stem

    print(f"[+] Baixando vídeo (qualidade: {quality})...")
    ydl_opts = {
        "format": QUALITY_FORMATS.get(quality, QUALITY_FORMATS["lowest"]),
        "outtmpl": str(workspace / "source.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target, download=True)
            downloaded_path = Path(ydl.prepare_filename(info))
    except yt_dlp.utils.DownloadError as e:
        raise RuntimeError(f"Não consegui baixar o vídeo: {e}") from e

    title = info.get("title") or downloaded_path.stem
    return downloaded_path, title


def extract_audio(video_path: Path, workspace: Path) -> tuple[Optional[Path], float]:
    """Extrai áudio mono 16kHz comprimido (opus), tentando caber no limite de
    25MB do free tier da Groq. Se passar do limite mesmo após a primeira
    compressão, tenta de novo num bitrate menor.

    Retorna (caminho_do_audio_ou_None, duração_em_segundos). A duração vem do
    parsing do stderr do próprio ffmpeg — mais confiável entre containers do
    que depender de fps/contagem de frames do OpenCV, que falha (divisão por
    zero) em vídeo com fps não-padrão ou frame rate variável (comum em
    conteúdo de rede social reencodado).

    Ordem de checagem importa aqui: primeiro confirmamos que o ffmpeg
    conseguiu sequer ABRIR o arquivo de entrada ("Input #0" no stderr).
    Se não conseguiu (arquivo corrompido, codec não suportado, permissão),
    isso é uma FALHA real — não "vídeo sem áudio". A versão anterior checava
    "Audio:" antes de checar o input, e um ffmpeg que falha antes de sondar
    o stream cai na branch errada: reporta "sem áudio" quando na real é erro
    de extração, escondendo a causa raiz do usuário.
    """
    audio_path = workspace / "audio.ogg"

    def run_ffmpeg(bitrate_kbps: int) -> tuple[int, str]:
        cmd = [
            FFMPEG_BIN, "-y", "-i", str(video_path),
            "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "libopus", "-b:a", f"{bitrate_kbps}k",
            str(audio_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        return proc.returncode, proc.stderr

    rc, stderr = run_ffmpeg(bitrate_kbps=32)

    duration = 0.0
    m = DURATION_RE.search(stderr)
    if m:
        h, mi, s = m.groups()
        duration = int(h) * 3600 + int(mi) * 60 + float(s)

    input_probed_ok = "Input #0" in stderr
    has_audio_stream = "Audio:" in stderr

    if not input_probed_ok:
        print(f"[!] Falha ao extrair áudio (código {rc}):\n{stderr[-400:]}")
        return None, duration

    if not has_audio_stream:
        print("[!] Vídeo sem faixa de áudio — pulando transcrição, mantendo os frames.")
        return None, duration

    if rc != 0:
        print(f"[!] Falha ao extrair áudio (código {rc}):\n{stderr[-400:]}")
        return None, duration

    if audio_path.stat().st_size > SAFETY_MARGIN_BYTES:
        print("[+] Áudio grande após compressão inicial, recomprimindo em bitrate menor...")
        rc, stderr = run_ffmpeg(bitrate_kbps=16)
        if rc != 0 or audio_path.stat().st_size > GROQ_MAX_UPLOAD_BYTES:
            print(
                "[!] Mesmo comprimido, o áudio passa do limite de 25MB do free tier "
                "(vídeo muito longo). Chunking não está implementado nesta versão — "
                "fica como próximo passo se você for processar vídeos de horas."
            )
            return None, duration

    return audio_path, duration


def transcribe(audio_path: Path, model: str) -> dict:
    """Transcreve via Groq Whisper API. Erros de auth/rate-limit/payload geram
    mensagem clara em vez de traceback bruto."""
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError(
            'GROQ_API_KEY não encontrada. Crie uma gratuita em console.groq.com '
            'e exporte: export GROQ_API_KEY="sua_chave"'
        )

    client = groq.Groq(api_key=api_key)
    print(f"[+] Transcrevendo via Groq ({model})...")
    try:
        with open(audio_path, "rb") as f:
            result = client.audio.transcriptions.create(
                file=(audio_path.name, f.read()),
                model=model,
                response_format="verbose_json",
            )
        return result.model_dump()
    except groq.AuthenticationError as e:
        raise RuntimeError(f"GROQ_API_KEY inválida: {e}") from e
    except groq.RateLimitError as e:
        raise RuntimeError(
            f"Limite de uso da Groq atingido (free tier: 2000 req/dia, 7200s áudio/hora): {e}"
        ) from e
    except groq.APIStatusError as e:
        raise RuntimeError(f"Groq recusou a requisição (status {e.status_code}): {e}") from e
    except groq.APIConnectionError as e:
        raise RuntimeError(f"Falha de conexão com a Groq: {e}") from e


def extract_frames(
    video_path: Path, duration: float, workspace: Path, max_frames: int = 24
) -> list[tuple[float, Path]]:
    """Amostra frames por TEMPO real (cv2.CAP_PROP_POS_MSEC), não por contagem
    de frames / fps assumido constante. Evita dois bugs do approach anterior:
    divisão por zero quando fps==0, e desalinhamento frame↔fala em vídeo de
    frame rate variável."""
    frames_dir = workspace / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV não conseguiu abrir o vídeo: {video_path}")

    if duration <= 0:
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        duration = (frame_count / fps) if fps > 0 else 60.0  # fallback conservador

    saved: list[tuple[float, Path]] = []
    step = duration / max_frames
    for i in range(max_frames):
        cap.set(cv2.CAP_PROP_POS_MSEC, i * step * 1000)
        ret, frame = cap.read()
        if not ret:
            continue  # ponto ilegível (corrupção/fora do range) — pula, não derruba o resto
        actual_seconds = round(cap.get(cv2.CAP_PROP_POS_MSEC) / 1000, 2)
        frame_path = frames_dir / f"frame_{i:03d}.jpg"
        cv2.imwrite(str(frame_path), frame)
        saved.append((actual_seconds, frame_path))

    cap.release()
    return saved


def build_report(
    title: str,
    duration: float,
    transcription: Optional[dict],
    frames: list[tuple[float, Path]],
    output_path: Path,
) -> None:
    """Monta o relatório markdown final.

    Três casos cobertos explicitamente — a versão anterior só cobria o
    primeiro, e silenciosamente gerava uma tabela "Timeline" vazia (cabeçalho
    sem linhas) nos outros dois, mesmo com frames extraídos e salvos em disco:

    1. Há segments (transcrição com timestamps) -> timeline completa,
       casando cada fala com o frame temporalmente mais próximo.
    2. Não há segments mas há texto corrido (Groq devolveu sem timestamps)
       -> mostra o texto completo e, se houver frames, uma tabela só de
       frames (sem tentar casar com fala, já que não há timestamp por trecho).
    3. Não há transcrição nenhuma (vídeo sem áudio, ou transcrição falhou)
       mas há frames -> tabela só de frames. Esse é exatamente o caso que a
       documentação promete suportar ("relatório sai só com frames") e que
       antes saía vazio.
    """
    segments = transcription.get("segments") if transcription else None
    full_text = transcription.get("text") if transcription else None

    lines = [f"# Análise de Vídeo: {title}\n\n", f"- **Duração:** {int(duration)}s\n"]

    if not transcription:
        lines.append("\n*(sem transcrição — vídeo sem áudio, ou a etapa de transcrição falhou)*\n")

    def append_frames_only_table() -> None:
        lines.append("\n## Frames\n\n| Tempo | Frame |\n|---|---|\n")
        for t, frame_path in frames:
            mm, ss = divmod(int(t), 60)
            lines.append(f"| {mm:02d}:{ss:02d} | ![t={int(t)}s](./frames/{frame_path.name}) |\n")

    if segments:
        lines.append("\n## Timeline\n\n| Tempo | Frame | Fala |\n|---|---|\n")
        for seg in segments:
            start = seg["start"]
            text = seg["text"].strip()
            if frames:
                closest = min(frames, key=lambda f: abs(f[0] - start))
                img = f"![t={int(start)}s](./frames/{closest[1].name})"
            else:
                img = "N/A"
            mm, ss = divmod(int(start), 60)
            lines.append(f"| {mm:02d}:{ss:02d} | {img} | {text} |\n")
    elif full_text:
        lines.append(f"\n## Transcrição completa\n\n{full_text}\n")
        if frames:
            append_frames_only_table()
    elif frames:
        append_frames_only_table()

    output_path.write_text("".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Analisador de vídeo cloud-first")
    parser.add_argument("target", help="URL (YouTube e outros sites suportados pelo yt-dlp) ou caminho de arquivo local")
    parser.add_argument("--max-frames", type=int, default=24)
    parser.add_argument(
        "--model", default="whisper-large-v3-turbo",
        choices=["whisper-large-v3-turbo", "whisper-large-v3"],
    )
    parser.add_argument(
        "--quality", default="lowest",
        choices=["lowest", "balanced", "best"],
        help="Qualidade de download pra URLs. 'lowest' (default) é mais rápido e "
             "suficiente pra transcrição. Use 'balanced' ou 'best' se for analisar "
             "detalhe visual fino nos frames (texto na tela, UI). Não afeta arquivo local.",
    )
    parser.add_argument("--workspace", default="./video_workspace")
    parser.add_argument(
        "--keep-workspace", action="store_true",
        help="Não limpa o workspace de execuções anteriores antes de começar",
    )
    args = parser.parse_args()

    workspace = Path(args.workspace)
    if workspace.exists() and not args.keep_workspace:
        shutil.rmtree(workspace)
    workspace.mkdir(parents=True, exist_ok=True)

    try:
        video_path, title = acquire_video(args.target, workspace, args.quality)
    except (FileNotFoundError, RuntimeError) as e:
        print(f"\n[ERRO] {e}")
        sys.exit(1)

    audio_path, duration = extract_audio(video_path, workspace)

    transcription = None
    if audio_path:
        try:
            transcription = transcribe(audio_path, args.model)
        except RuntimeError as e:
            print(f"\n[!] Transcrição falhou, seguindo só com os frames: {e}")

    try:
        frames = extract_frames(video_path, duration, workspace, args.max_frames)
    except RuntimeError as e:
        print(f"\n[ERRO] {e}")
        sys.exit(1)

    report_path = workspace / "video_report.md"
    build_report(title, duration, transcription, frames, report_path)
    print(f"\n[OK] Relatório pronto: {report_path}")


if __name__ == "__main__":
    main()
