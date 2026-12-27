#!/usr/bin/env python3
"""
Gunfight Lab — Particionador de Vídeos (Detecção de Trocações & Corte de Clipes)

Uso:
  python3 scripts/particionar.py detectar "/caminho/partida.mp4" --jogo "Warzone"
  python3 scripts/particionar.py exportar
"""

import argparse
import array
import concurrent.futures
import json
import math
import os
import shutil
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "data" / "gunfights.json"
CLIPS_DIR = ROOT_DIR / "clips"
STORYBOARDS_DIR = ROOT_DIR / "data" / "storyboards"
HIGHLIGHTS_DIR = ROOT_DIR / "highlights"


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def load_data() -> dict:
    if not DATA_FILE.exists():
        return {"version": 1, "project": "Gunfight Lab", "video_dir": "", "gunfights": []}
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_data(data: dict) -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def detect_action_segments(
    video_path: Path,
    pre_seconds: float = 8.0,
    post_seconds: float = 5.0,
    merge_gap: float = 12.0,
    sensitivity: float = 1.55,
    max_events: int = 90,
    skip_initial_sec: float = 45.0,
) -> list[dict]:
    """
    Analisa a energia do áudio por segundo usando ffmpeg -> PCM 8kHz mono (sem dependências externas).
    Ignora os primeiros `skip_initial_sec` segundos (lobby/avião/paraquedas) e agrupa picos de ação.
    """
    if not has_ffmpeg():
        raise RuntimeError(
            "ffmpeg não encontrado. Instale com: sudo apt install ffmpeg"
        )
    if not video_path.exists():
        raise FileNotFoundError(f"Vídeo não encontrado: {video_path}")

    sample_rate = 8000
    cmd = [
        "ffmpeg",
        "-v", "error",
        "-i", str(video_path),
        "-vn",
        "-ac", "1",
        "-ar", str(sample_rate),
        "-f", "s16le",
        "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdout is not None

    bytes_per_sec = sample_rate * 2  # 16-bit signed PCM
    rms_values: list[float] = []

    while True:
        chunk = proc.stdout.read(bytes_per_sec)
        if not chunk:
            break
        if len(chunk) < 2:
            break
        if len(chunk) % 2 == 1:
            chunk = chunk[:-1]
        samples = array.array("h")
        samples.frombytes(chunk)
        if not samples:
            continue
        mean_sq = sum(s * s for s in samples) / len(samples)
        rms_values.append(math.sqrt(mean_sq))

    _, err = proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"Erro no ffmpeg: {err.decode('utf-8', errors='ignore')}")

    if not rms_values:
        return []

    total_duration = float(len(rms_values))
    mean_rms = sum(rms_values) / len(rms_values)
    variance = sum((v - mean_rms) ** 2 for v in rms_values) / len(rms_values)
    std_rms = math.sqrt(variance)
    threshold = mean_rms + sensitivity * std_rms

    # Segundos com pico de áudio (ignorando início de lobby/paraquedas quando o vídeo for longo)
    min_sec = int(skip_initial_sec) if total_duration > (skip_initial_sec + 60.0) else 0
    hot_seconds = [idx for idx, val in enumerate(rms_values) if idx >= min_sec and val >= threshold]
    if not hot_seconds:
        return []

    # Agrupar picos próximos em um único evento de trocação
    clusters: list[tuple[int, int, float]] = []
    start_s = hot_seconds[0]
    end_s = hot_seconds[0]
    peak_val = rms_values[start_s]

    for sec in hot_seconds[1:]:
        if sec - end_s <= merge_gap:
            end_s = sec
            if rms_values[sec] > peak_val:
                peak_val = rms_values[sec]
        else:
            clusters.append((start_s, end_s, peak_val))
            start_s = sec
            end_s = sec
            peak_val = rms_values[sec]
    clusters.append((start_s, end_s, peak_val))

    # Se houver muitos eventos, priorizar os de maior intensidade e manter ordem cronológica
    if len(clusters) > max_events:
        clusters = sorted(clusters, key=lambda c: c[2], reverse=True)[:max_events]
        clusters.sort(key=lambda c: c[0])

    segments = []
    for c_start, c_end, _ in clusters:
        seg_start = max(0.0, c_start - pre_seconds)
        seg_end = min(total_duration, c_end + post_seconds)
        segments.append({
            "start_sec": round(seg_start, 2),
            "end_sec": round(seg_end, 2),
            "peak_sec": round(float(c_start), 2),
        })

    return segments


def export_clip(video_path: Path, start_sec: float, end_sec: float, output_name: str) -> Path:
    """Corta fisicamente um segmento do vídeo sem re-encodar (-c copy)."""
    if not has_ffmpeg():
        raise RuntimeError(
            "ffmpeg não encontrado. Instale com: sudo apt install ffmpeg"
        )
    if not video_path.exists():
        raise FileNotFoundError(f"Vídeo não encontrado: {video_path}")

    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in output_name)
    out_path = CLIPS_DIR / f"{safe_name}.mp4"

    duration = max(1.0, end_sec - start_sec)
    cmd = [
        "ffmpeg",
        "-y",
        "-v", "error",
        "-ss", f"{start_sec:.2f}",
        "-i", str(video_path),
        "-t", f"{duration:.2f}",
        "-c", "copy",
        "-avoid_negative_ts", "1",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Erro ao exportar clipe: {res.stderr}")
    return out_path


def cmd_detectar(args: argparse.Namespace) -> None:
    video_path = Path(args.video).expanduser().resolve()
    print(f"Analisando áudio de: {video_path.name} ...")
    segments = detect_action_segments(
        video_path=video_path,
        pre_seconds=args.antes,
        post_seconds=args.depois,
        merge_gap=args.gap,
        sensitivity=args.sensibilidade,
    )
    print(f"Encontrados {len(segments)} possíveis momentos de trocação.")

    data = load_data()
    if not data.get("video_dir"):
        data["video_dir"] = str(video_path.parent)

    added = 0
    for seg in segments:
        entry = {
            "id": str(uuid.uuid4())[:8],
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "status": "pendente",
            "game": args.jogo,
            "video_path": str(video_path),
            "video_name": video_path.name,
            "start_sec": seg["start_sec"],
            "end_sec": seg["end_sec"],
            "result": "derrota",
            "distance": "curta",
            "root_cause": "nao_classificado",
            "cqb_detail": "",
            "weapon": "",
            "notes": "Detectado automaticamente por pico de áudio — revisar no Gunfight Lab.",
            "exported_clip": "",
        }
        data["gunfights"].append(entry)
        added += 1

    save_data(data)
    print(f"Salvos {added} marcadores pendentes em {DATA_FILE}.")
    print("Abra o Gunfight Lab (./start.sh) para revisar em câmera lenta e classificar!")


def cmd_exportar(args: argparse.Namespace) -> None:
    data = load_data()
    items = data.get("gunfights", [])
    if args.apenas_revisados:
        items = [g for g in items if g.get("status") == "revisado"]

    exported_count = 0
    for g in items:
        if g.get("exported_clip") and Path(g["exported_clip"]).exists() and not args.sobrescrever:
            continue
        vpath = Path(g["video_path"])
        if not vpath.exists():
            print(f"[PULADO] Vídeo não encontrado: {vpath}")
            continue
        game_slug = g.get("game", "fps").lower().replace(" ", "_")
        cause_slug = g.get("root_cause", "clip")
        out_name = f"{game_slug}_{g['id']}_{cause_slug}"
        out_file = export_clip(vpath, float(g["start_sec"]), float(g["end_sec"]), out_name)
        g["exported_clip"] = str(out_file)
        exported_count += 1
        print(f"[OK] Exportado: {out_file.name}")

    save_data(data)
    print(f"Total exportado: {exported_count} clipes em {CLIPS_DIR}")


def generate_storyboard_for_entry(g: dict, overwrite: bool = False) -> tuple[str, str]:
    """Gera uma grade 4x2 (8 frames) leve em JPG para análise rápida por IA."""
    gid = g["id"]
    out_path = STORYBOARDS_DIR / f"{gid}.jpg"
    if out_path.exists() and not overwrite:
        return (gid, "skipped")

    vpath = Path(g.get("video_path", ""))
    if not vpath.exists():
        return (gid, "missing")

    start = max(0.0, float(g.get("start_sec", 0.0)))
    end = float(g.get("end_sec", start + 13.0))
    duration = max(2.0, end - start)
    fps_expr = f"8/{duration:.2f}"

    cmd = [
        "ffmpeg",
        "-y",
        "-v", "error",
        "-ss", f"{start:.2f}",
        "-t", f"{duration:.2f}",
        "-i", str(vpath),
        "-vf", f"fps={fps_expr},scale=640:-1,tile=4x2",
        "-frames:v", "1",
        "-q:v", "4",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_path.exists():
        return (gid, f"error: {res.stderr.strip()}")
    return (gid, "ok")


def cmd_storyboards(args: argparse.Namespace) -> None:
    if not has_ffmpeg():
        raise RuntimeError("ffmpeg não encontrado. Instale com: sudo apt install ffmpeg")

    STORYBOARDS_DIR.mkdir(parents=True, exist_ok=True)
    data = load_data()
    items = data.get("gunfights", [])
    if not items:
        print("Nenhuma trocação encontrada em data/gunfights.json.")
        return

    workers = max(1, min(args.workers, os.cpu_count() or 4))
    print(f"Gerando storyboards (8 frames) para {len(items)} cortes usando {workers} threads...")

    ok = skipped = missing = errors = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(generate_storyboard_for_entry, g, args.sobrescrever) for g in items]
        for idx, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            gid, status = fut.result()
            if status == "ok":
                ok += 1
            elif status == "skipped":
                skipped += 1
            elif status == "missing":
                missing += 1
            else:
                errors += 1
                print(f"  [ERRO] {gid}: {status}")
            if idx % 20 == 0 or idx == len(items):
                print(f"  Progresso: {idx}/{len(items)} (ok={ok}, pulados={skipped}, erros={errors})")

    print(f"Concluído! {ok} gerados, {skipped} já existiam, {missing} vídeos ausentes, {errors} erros.")
    print(f"Pasta: {STORYBOARDS_DIR}")


def export_highlight_16x9(video_path: Path, start_sec: float, end_sec: float, out_path: Path) -> None:
    duration = max(1.0, end_sec - start_sec)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{start_sec:.2f}",
        "-i", str(video_path),
        "-t", f"{duration:.2f}",
        "-c", "copy",
        "-avoid_negative_ts", "1",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Erro 16:9: {res.stderr}")


def export_highlight_9x16(
    video_path: Path, start_sec: float, end_sec: float, out_path: Path, estilo: str = "blur"
) -> None:
    duration = max(1.0, end_sec - start_sec)
    if estilo == "crop":
        # Preenche 100% da tela vertical 1080x1920 centralizado na mira
        vf = "scale=-1:1920,crop=1080:1920"
    else:
        # Fundo desfocado 9:16 + gameplay nítida 1080px centralizada (mantém HUD/killfeed visível)
        vf = (
            "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,boxblur=24:4[bg];"
            "[0:v]scale=1080:-2[fg];"
            "[bg][fg]overlay=(W-w)/2:(H-h)/2"
        )

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{start_sec:.2f}",
        "-i", str(video_path),
        "-t", f"{duration:.2f}",
        "-filter_complex" if estilo != "crop" else "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Erro 9:16: {res.stderr}")


def cmd_highlights(args: argparse.Namespace) -> None:
    if not has_ffmpeg():
        raise RuntimeError("ffmpeg não encontrado. Instale com: sudo apt install ffmpeg")

    data = load_data()
    if args.ids:
        wanted = set(args.ids)
        items = [g for g in data.get("gunfights", []) if g.get("id") in wanted]
    else:
        items = [
            g for g in data.get("gunfights", [])
            if g.get("highlight") or "[HIGHLIGHT]" in (g.get("notes") or "").upper()
        ]
    if not items:
        print("Nenhum highlight encontrado para exportar.")
        return

    dir_16 = HIGHLIGHTS_DIR / "youtube_16x9"
    dir_9 = HIGHLIGHTS_DIR / "vertical_9x16"
    dir_16.mkdir(parents=True, exist_ok=True)
    if not args.apenas_16x9:
        dir_9.mkdir(parents=True, exist_ok=True)

    print(f"Exportando {len(items)} highlight(s) (estilo vertical: {args.estilo})...")
    done = 0
    for g in items:
        vpath = Path(g.get("video_path", ""))
        if not vpath.exists():
            print(f"  [PULADO] Vídeo não encontrado: {vpath}")
            continue

        start = max(0.0, float(g.get("start_sec", 0.0)))
        end = float(g.get("end_sec", start + 15.0))
        weapon_slug = "".join(c if c.isalnum() else "_" for c in (g.get("weapon") or "play")).strip("_").lower()
        base_name = f"highlight_{g['id']}_{weapon_slug}"

        out_16 = dir_16 / f"{base_name}_16x9.mp4"
        if args.sobrescrever or not out_16.exists():
            export_highlight_16x9(vpath, start, end, out_16)
            print(f"  [16:9 OK] {out_16.name}")

        if not args.apenas_16x9:
            out_9 = dir_9 / f"{base_name}_9x16_{args.estilo}.mp4"
            if args.sobrescrever or not out_9.exists():
                export_highlight_9x16(vpath, start, end, out_9, estilo=args.estilo)
                print(f"  [9:16 OK] {out_9.name}")
        done += 1

    print(f"\nPronto! {done} highlight(s) exportado(s) em:")
    print(f"  - YouTube (16:9): {dir_16}")
    if not args.apenas_16x9:
        print(f"  - Shorts/Reels/TikTok (9:16): {dir_9}")


def next_session_label(data: dict) -> str:
    existing = []
    for g in data.get("gunfights", []):
        s = g.get("session", "")
        if s.startswith("Sessão "):
            parts = s.split()
            if len(parts) >= 2 and parts[1].isdigit():
                existing.append(int(parts[1]))
    num = (max(existing) + 1) if existing else 1
    today = datetime.now().strftime("%d/%m")
    return f"Sessão {num:02d} ({today})"


def cmd_sessao(args: argparse.Namespace) -> None:
    """Pipeline 1-clique: detecta novos vídeos da pasta + gera storyboards 4x2 para IA."""
    if not has_ffmpeg():
        raise RuntimeError("ffmpeg não encontrado. Instale com: sudo apt install ffmpeg")

    data = load_data()
    video_dir = args.pasta or data.get("video_dir", "")
    if not video_dir:
        raise RuntimeError("Informe --pasta ou configure o diretório de vídeos no Gunfight Lab.")
    base = Path(video_dir).expanduser().resolve()
    if not base.is_dir():
        raise FileNotFoundError(f"Pasta não encontrada: {base}")

    video_exts = {".mp4", ".mkv", ".mov", ".webm", ".m4v"}
    videos = []
    for root, dirs, files in os.walk(base):
        rel_depth = len(Path(root).relative_to(base).parts)
        dirs[:] = [d for d in sorted(dirs) if not d.startswith(".") and rel_depth < 3]
        for fname in sorted(files):
            p = Path(root) / fname
            if p.suffix.lower() in video_exts:
                videos.append((str(p.relative_to(base)), p.resolve()))

    already_scanned = {g.get("video_path") for g in data.get("gunfights", []) if g.get("video_path")}
    session_name = args.nome or next_session_label(data)
    new_entries = []
    processed = skipped = 0

    for rel_name, vpath in videos:
        if str(vpath) in already_scanned:
            skipped += 1
            continue
        print(f"[{processed + 1}] Analisando áudio: {rel_name} ...")
        segments = detect_action_segments(vpath, sensitivity=args.sensibilidade)
        processed += 1
        for seg in segments:
            entry = {
                "id": str(uuid.uuid4())[:8],
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "session": session_name,
                "status": "pendente",
                "game": args.jogo,
                "video_path": str(vpath),
                "video_name": rel_name,
                "start_sec": seg["start_sec"],
                "end_sec": seg["end_sec"],
                "result": "derrota",
                "distance": "curta",
                "root_cause": "nao_classificado",
                "cqb_detail": "",
                "weapon": "",
                "highlight": False,
                "notes": "Detectado automaticamente — aguardando análise IA.",
                "exported_clip": "",
            }
            data["gunfights"].append(entry)
            new_entries.append(entry)

    data["video_dir"] = str(base)
    save_data(data)
    print(f"Áudio concluído ({session_name}): {processed} vídeo(s) novo(s), {skipped} pulado(s), {len(new_entries)} cortes.")

    if new_entries:
        STORYBOARDS_DIR.mkdir(parents=True, exist_ok=True)
        workers = max(1, min(args.workers, os.cpu_count() or 4))
        print(f"Gerando {len(new_entries)} storyboards (imagens 4x2 para IA) com {workers} threads...")
        ok = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            for _, status in ex.map(lambda g: generate_storyboard_for_entry(g, False), new_entries):
                if status == "ok":
                    ok += 1
        print(f"Pronto! {ok} storyboards salvos em {STORYBOARDS_DIR}. Pode chamar a IA para analisar a {session_name}!")


def main() -> None:
    parser = argparse.ArgumentParser(description="Gunfight Lab — Particionador de Vídeos")
    sub = parser.add_subparsers(dest="command", required=True)

    p_det = sub.add_parser("detectar", help="Detecta picos de trocação pelo áudio e cria marcadores")
    p_det.add_argument("video", help="Caminho do arquivo de vídeo (.mp4, .mkv, etc.)")
    p_det.add_argument("--jogo", default="Warzone", choices=["Warzone", "BF6 Redsec"])
    p_det.add_argument("--antes", type=float, default=8.0, help="Segundos antes do pico (padrão: 8)")
    p_det.add_argument("--depois", type=float, default=5.0, help="Segundos depois do pico (padrão: 5)")
    p_det.add_argument("--gap", type=float, default=12.0, help="Agrupar picos dentro de X segundos (padrão: 12)")
    p_det.add_argument("--sensibilidade", type=float, default=1.4, help="Limiar de desvio-padrão (menor = mais sensível)")
    p_det.set_defaults(func=cmd_detectar)

    p_exp = sub.add_parser("exportar", help="Exporta os clipes marcados para arquivos .mp4 individuais")
    p_exp.add_argument("--apenas-revisados", action="store_true", help="Exportar só trocações já revisadas")
    p_exp.add_argument("--sobrescrever", action="store_true", help="Re-exportar clipes já existentes")
    p_exp.set_defaults(func=cmd_exportar)

    p_sb = sub.add_parser("storyboards", help="Gera imagens 4x2 (8 frames) de cada corte para análise automática por IA")
    p_sb.add_argument("--workers", type=int, default=4, help="Número de threads paralelas (padrão: 4)")
    p_sb.add_argument("--sobrescrever", action="store_true", help="Regerar storyboards já existentes")
    p_sb.set_defaults(func=cmd_storyboards)

    p_hl = sub.add_parser("highlights", help="Exporta os Highlights em 16:9 (YouTube) e 9:16 vertical (Shorts/Reels/TikTok)")
    p_hl.add_argument("--ids", nargs="+", help="Exportar apenas IDs específicos (ex: --ids a04cbeda f2545448)")
    p_hl.add_argument("--estilo", choices=["blur", "crop"], default="blur", help="Estilo 9:16: 'blur' (fundo desfocado, mostra HUD) ou 'crop' (tela cheia na mira)")
    p_hl.add_argument("--apenas-16x9", action="store_true", help="Exportar somente 16:9 sem gerar vertical")
    p_hl.add_argument("--sobrescrever", action="store_true", help="Re-exportar highlights já existentes")
    p_hl.set_defaults(func=cmd_highlights)

    p_ses = sub.add_parser("sessao", help="Pipeline 1-clique: detecta novos vídeos da pasta + gera storyboards 4x2 para IA")
    p_ses.add_argument("--pasta", default="", help="Pasta dos vídeos (usa a configurada se omitido)")
    p_ses.add_argument("--jogo", default="Warzone", choices=["Warzone", "BF6 Redsec"])
    p_ses.add_argument("--nome", default="", help="Nome da sessão (ex: 'Sessão 02')")
    p_ses.add_argument("--sensibilidade", type=float, default=1.55)
    p_ses.add_argument("--workers", type=int, default=4)
    p_ses.set_defaults(func=cmd_sessao)

    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
