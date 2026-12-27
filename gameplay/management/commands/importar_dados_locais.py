"""
Comando de migração dos dados já analisados no protótipo (data/gunfights.json,
data/storyboards/, highlights/youtube_16x9/, highlights/vertical_9x16/)
para o banco Django + MinIO (ou media/ local), vinculados ao login do usuário.

Uso:
  python manage.py importar_dados_locais --username lucas
  python manage.py importar_dados_locais --username lucas --cut-cqb-from-hd
"""
import json
import subprocess
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.utils.text import slugify

from gameplay.models import Game, GunfightClip, Session, SetupProfile


class Command(BaseCommand):
    help = 'Importa data/gunfights.json, storyboards e highlights para o banco + MinIO vinculados a um usuário.'

    def add_arguments(self, parser):
        parser.add_argument('--username', required=True, help='Username do usuário dono dos dados')
        parser.add_argument(
            '--skip-media',
            action='store_true',
            help='Importar apenas metadados (sem fazer upload dos arquivos para MinIO/media)',
        )
        parser.add_argument(
            '--cut-cqb-from-hd',
            action='store_true',
            help='Corta e sobe também os vídeos das derrotas em Curta Distância direto do HD externo (se montado)',
        )

    def _find_file_by_id(self, directory: Path, ext_id: str, suffix: str = '.mp4') -> Path | None:
        if not directory.exists():
            return None
        for p in sorted(directory.glob(f'*{ext_id}*{suffix}')):
            if p.is_file():
                return p
        return None

    def _cut_segment_temp(self, src_video: Path, start_sec: float, end_sec: float, out_path: Path) -> bool:
        duration = max(2.0, end_sec - start_sec)
        cmd = [
            'ffmpeg', '-y', '-v', 'error',
            '-ss', f'{max(0.0, start_sec):.2f}',
            '-i', str(src_video),
            '-t', f'{duration:.2f}',
            '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '24',
            '-vf', 'scale=1280:-2',
            '-c:a', 'aac', '-b:a', '128k',
            '-movflags', '+faststart',
            str(out_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        return res.returncode == 0 and out_path.exists()

    def handle(self, *args, **options):
        username = options['username']
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist as exc:
            raise CommandError(
                f"Usuário '{username}' não encontrado. Crie antes com: python manage.py createsuperuser"
            ) from exc

        base_dir = Path(settings.BASE_DIR)
        json_path = base_dir / 'data' / 'gunfights.json'
        sb_dir = base_dir / 'data' / 'storyboards'
        hl_16_dir = base_dir / 'highlights' / 'youtube_16x9'
        hl_9_dir = base_dir / 'highlights' / 'vertical_9x16'
        clips_dir = base_dir / 'clips'

        if not json_path.exists():
            raise CommandError(f'Arquivo não encontrado: {json_path}')

        with open(json_path, 'r', encoding='utf-8') as f:
            raw = json.load(f)

        items = raw.get('gunfights', [])
        storage_mode = 'MinIO (S3)' if settings.USE_MINIO else 'Local (media/)'
        self.stdout.write(self.style.NOTICE(
            f'Importando {len(items)} trocações para @{user.username} | Storage: {storage_mode}'
        ))

        # 1. Jogos padrão
        wz, _ = Game.objects.get_or_create(slug='warzone', defaults={'name': 'Warzone'})
        bf, _ = Game.objects.get_or_create(slug='bf6-redsec', defaults={'name': 'BF6 Redsec'})

        # 2. Setups iniciais auditados
        SetupProfile.objects.get_or_create(
            user=user,
            game=wz,
            title='Xbox Series S + GameSir G7 Pro (Auditado 26/12)',
            defaults={
                'platform': 'Xbox Series S (120Hz)',
                'monitor': 'LG UltraGear 24"',
                'controller': 'GameSir G7 Pro Wuchang (L4=A, R4=B, L5=X, R5=Y)',
                'fov': 110,
                'sensitivity': '1.40 / 1.40',
                'ads_multiplier': 'Zoom baixo 0.80 · 2x-7x 0.90 · Transição Instantânea',
                'response_curve': 'Dinâmico',
                'deadzones': 'GameSir Nexus 0% | Jogo: Esq 3/50, Dir 3/99, Gatilhos 0/0',
                'notes': 'Câmera 50%, Profundidade de campo OFF, Granulação 0.00, Transposição aérea OFF.',
            },
        )
        SetupProfile.objects.get_or_create(
            user=user,
            game=bf,
            title='Xbox Series S + GameSir G7 Pro (Auditado 26/12)',
            defaults={
                'platform': 'Xbox Series S',
                'monitor': 'LG UltraGear 24"',
                'controller': 'GameSir G7 Pro Wuchang',
                'fov': 108,
                'sensitivity': 'Infantaria 38 (Vert 56)',
                'ads_multiplier': 'Zoom 80 (1x-2.5x: 95) · USA SIM (178)',
                'response_curve': 'Dinâmico (BF1)',
                'deadzones': 'GameSir Nexus 0% | Jogo: Central 4, Axial 0, Gatilhos 0/5',
                'notes': 'Desfoque 0/0, Movimento câmera 50, Balanço reduzido SIM, Aberração/Vinheta/Granulado NÃO.',
            },
        )

        # 3. Trocações + Upload de mídia
        created_count = updated_count = sb_uploaded = vid_uploaded = vert_uploaded = 0

        for idx, g in enumerate(items, 1):
            game_name = g.get('game') or 'Warzone'
            game_obj, _ = Game.objects.get_or_create(
                slug=slugify(game_name),
                defaults={'name': game_name},
            )

            session_name = g.get('session') or 'Sessão 01 (26/12)'
            session_obj, _ = Session.objects.get_or_create(
                user=user,
                name=session_name,
                defaults={
                    'game': game_obj,
                    'weekly_focus': 'Regra da Porta & do Reset (cover + recarregar protegido após a 1ª kill)',
                },
            )

            ext_id = g['id']
            is_hl = bool(g.get('highlight') or '[HIGHLIGHT]' in (g.get('notes') or '').upper())

            clip, created = GunfightClip.objects.update_or_create(
                user=user,
                external_id=ext_id,
                defaults={
                    'game': game_obj,
                    'session': session_obj,
                    'status': g.get('status', 'revisado'),
                    'result': g.get('result', 'derrota'),
                    'distance': g.get('distance', 'curta'),
                    'root_cause': g.get('root_cause', 'nao_classificado'),
                    'weapon': g.get('weapon', ''),
                    'highlight': is_hl,
                    'notes': g.get('notes', ''),
                    'source_video_name': g.get('video_name', ''),
                    'start_sec': float(g.get('start_sec', 0.0)),
                    'end_sec': float(g.get('end_sec', 15.0)),
                },
            )
            if created:
                created_count += 1
            else:
                updated_count += 1

            if options['skip_media']:
                continue

            # Upload Storyboard JPG
            sb_file = sb_dir / f'{ext_id}.jpg'
            if sb_file.exists() and not clip.storyboard_image:
                with open(sb_file, 'rb') as fp:
                    clip.storyboard_image.save(sb_file.name, File(fp), save=True)
                sb_uploaded += 1

            # Upload Vídeo 16:9 (procura em highlights/youtube_16x9 e clips/)
            vid_file = self._find_file_by_id(hl_16_dir, ext_id) or self._find_file_by_id(clips_dir, ext_id)
            if vid_file and not clip.video_file:
                with open(vid_file, 'rb') as fp:
                    clip.video_file.save(vid_file.name, File(fp), save=True)
                vid_uploaded += 1
            elif (
                options['cut_cqb_from_hd']
                and not clip.video_file
                and clip.distance == 'curta'
                and clip.result == 'derrota'
            ):
                src_hd = Path(g.get('video_path', ''))
                if src_hd.exists():
                    with tempfile.TemporaryDirectory() as tmp:
                        out_tmp = Path(tmp) / f'{ext_id}_cqb_720p.mp4'
                        if self._cut_segment_temp(src_hd, clip.start_sec, clip.end_sec, out_tmp):
                            with open(out_tmp, 'rb') as fp:
                                clip.video_file.save(out_tmp.name, File(fp), save=True)
                            vid_uploaded += 1

            # Upload Vídeo Vertical 9:16
            vert_file = self._find_file_by_id(hl_9_dir, ext_id)
            if vert_file and not clip.vertical_file:
                with open(vert_file, 'rb') as fp:
                    clip.vertical_file.save(vert_file.name, File(fp), save=True)
                vert_uploaded += 1

            if idx % 25 == 0 or idx == len(items):
                self.stdout.write(
                    f'  Progresso: {idx}/{len(items)} | storyboards={sb_uploaded} | '
                    f'videos_16x9={vid_uploaded} | verticais_9x16={vert_uploaded}'
                )

        self.stdout.write(self.style.SUCCESS(
            f'Concluído! Criados: {created_count} | Atualizados: {updated_count} | '
            f'Storyboards: {sb_uploaded} | Vídeos 16:9: {vid_uploaded} | Verticais 9:16: {vert_uploaded}'
        ))
