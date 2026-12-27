import shutil
import subprocess
import tempfile
from pathlib import Path

from django.core.files.base import ContentFile


def has_ffmpeg() -> bool:
    return shutil.which('ffmpeg') is not None


def _download_clip_to_temp(clip, tmp_dir: Path) -> Path:
    local_in = tmp_dir / f'{clip.external_id}_in.mp4'
    with clip.video_file.open('rb') as src, open(local_in, 'wb') as dst:
        shutil.copyfileobj(src, dst)
    return local_in


def generate_storyboard_for_clip(clip) -> bool:
    """Gera storyboard 4x2 (8 frames) a partir do video_file (MinIO ou local) e salva em storyboard_image."""
    if not has_ffmpeg() or not clip.video_file:
        return False

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        local_in = _download_clip_to_temp(clip, tmp_dir)
        out_jpg = tmp_dir / f'{clip.external_id}.jpg'

        probe = subprocess.run(
            [
                'ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                '-of', 'default=noprint_wrappers=1:nokey=1', str(local_in),
            ],
            capture_output=True,
            text=True,
        )
        try:
            duration = max(2.0, float((probe.stdout or '15').strip()))
        except ValueError:
            duration = 15.0

        cmd = [
            'ffmpeg', '-y', '-v', 'error',
            '-i', str(local_in),
            '-vf', f'fps=8/{duration:.2f},scale=640:-1,tile=4x2',
            '-frames:v', '1', '-q:v', '4',
            str(out_jpg),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out_jpg.exists():
            return False

        clip.storyboard_image.save(
            f'{clip.external_id}.jpg',
            ContentFile(out_jpg.read_bytes()),
            save=True,
        )
        return True


def generate_vertical_for_clip(clip, estilo: str = 'blur') -> bool:
    """Converte o video_file 16:9 em 9:16 (1080x1920) e salva em vertical_file (MinIO ou local)."""
    if not has_ffmpeg() or not clip.video_file:
        return False

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        local_in = _download_clip_to_temp(clip, tmp_dir)
        out_mp4 = tmp_dir / f'{clip.external_id}_9x16_{estilo}.mp4'

        if estilo == 'crop':
            vf = 'scale=-1:1920,crop=1080:1920'
            flag = '-vf'
        else:
            vf = (
                '[0:v]scale=1080:1920:force_original_aspect_ratio=increase,'
                'crop=1080:1920,boxblur=24:4[bg];'
                '[0:v]scale=1080:-2[fg];'
                '[bg][fg]overlay=(W-w)/2:(H-h)/2'
            )
            flag = '-filter_complex'

        cmd = [
            'ffmpeg', '-y', '-v', 'error',
            '-i', str(local_in),
            flag, vf,
            '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
            '-pix_fmt', 'yuv420p',
            '-c:a', 'aac', '-b:a', '192k',
            '-movflags', '+faststart',
            str(out_mp4),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out_mp4.exists():
            return False

        clip.vertical_file.save(
            f'{clip.external_id}_9x16_{estilo}.mp4',
            ContentFile(out_mp4.read_bytes()),
            save=True,
        )
        return True
