# Watch Video

🇧🇷 [Versão em Português](README.md)

Cloud-first video analyzer: produces a transcript + synchronized frame
timeline as markdown, from a URL (YouTube, Vimeo, X/Twitter, TikTok, and any
other site supported by yt-dlp) or a local file. Works as a Claude
Code/Cowork skill or as a standalone command-line script.

## Why this exists

The biggest barrier to video tooling is installation: ffmpeg missing from
PATH on Windows, GPU dependencies, heavy local models. This skill removes
all of that:

- **Transcription** runs in the cloud via the
  [Groq Whisper API](https://console.groq.com) (free tier: 2,000
  requests/day, no credit card required).
- **Audio extraction** uses `imageio-ffmpeg`, which ships a static ffmpeg
  binary bundled inside the pip package itself — zero PATH configuration,
  zero runtime download.
- **Frame extraction** uses plain OpenCV (lightweight CPU decode, no GPU).

End result: `pip install` once, export one free API key, and from then on it
behaves like an installed app — no system-level dependencies to manage.

## Installation

```bash
git clone <this-repo-url>
cd watch-video
pip install -r scripts/requirements.txt
```

Create a free key at [console.groq.com](https://console.groq.com) (no credit
card needed) and export it:

```bash
export GROQ_API_KEY="your_key_here"
```

On Windows (PowerShell):

```powershell
$env:GROQ_API_KEY = "your_key_here"
```

## Usage

```bash
python scripts/watch_video.py "https://youtube.com/watch?v=..."
python scripts/watch_video.py "/path/to/local_video.mp4"
```

### Options

| Flag | Default | Description |
|---|---|---|
| `--max-frames N` | 24 | How many frames to extract for the timeline |
| `--model` | `whisper-large-v3-turbo` | Use `whisper-large-v3` for higher accuracy |
| `--quality` | `lowest` | `lowest` (fastest, good enough for transcription), `balanced`, or `best` — use the latter two if you need to read fine visual detail in frames (on-screen text, UI). Only affects URL downloads; local files keep their original quality. |
| `--workspace PATH` | `./video_workspace` | Where to save output |
| `--keep-workspace` | off | Don't clear previous runs before starting |

### Output

```
video_workspace/
├── video_report.md   # transcript + timeline with frames
├── audio.ogg          # compressed audio sent for transcription
└── frames/            # extracted frames, ordered
```

The report (`video_report.md`) includes a table with timestamp, the
corresponding frame, and the spoken text at that moment. If the video has no
audio (or transcription fails), the report falls back to a frames-only table
instead of breaking.

## As a Claude Code / Cowork skill

Copy this whole folder into your environment's skills directory (or upload
the packaged `.skill` file). `SKILL.md` teaches Claude when and how to call
the script — no need to re-explain the workflow on every use.

## Known limitations

- **Audio size:** Groq's free tier accepts up to 25MB per direct upload. The
  script compresses audio (16kHz mono, ~32kbps) and recompresses at a lower
  bitrate if needed — but multi-hour videos can still exceed the limit.
  Chunking (splitting audio into parts) is not implemented in this version.
- **Private/removed videos** fail with a clear message via yt-dlp instead of
  hanging or crashing.
- **No GPU involved at any stage** — won't compete with GPU workloads (local
  image/video generation, fine-tuning, etc.) running on the same machine.

## License

MIT — see [LICENSE](LICENSE).
