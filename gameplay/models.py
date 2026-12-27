import uuid
from django.contrib.auth.models import User
from django.db import models

from common.models import Base
from common.utils import (
    clip_storyboard_upload_path,
    clip_vertical_upload_path,
    clip_video_upload_path,
    setup_screenshot_upload_path,
)


def _short_uuid() -> str:
    return uuid.uuid4().hex[:8]


class Game(Base):
    name = models.CharField(max_length=100, unique=True, verbose_name='Jogo')
    slug = models.SlugField(max_length=100, unique=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Jogo'
        verbose_name_plural = 'Jogos'

    def __str__(self):
        return self.name


class SetupProfile(Base):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='setups', verbose_name='Jogador')
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name='setups', verbose_name='Jogo')
    title = models.CharField(max_length=120, verbose_name='Nome do Setup')
    platform = models.CharField(max_length=80, default='Xbox Series S', verbose_name='Plataforma')
    monitor = models.CharField(max_length=120, blank=True, verbose_name='Monitor / Hz')
    controller = models.CharField(max_length=120, blank=True, verbose_name='Controle')
    fov = models.PositiveSmallIntegerField(default=110, verbose_name='FOV')
    sensitivity = models.CharField(max_length=80, blank=True, verbose_name='Sensibilidade')
    ads_multiplier = models.CharField(max_length=80, blank=True, verbose_name='Multiplicador ADS')
    response_curve = models.CharField(max_length=60, blank=True, verbose_name='Curva de Resposta')
    deadzones = models.CharField(max_length=120, blank=True, verbose_name='Deadzones (App / Jogo)')
    notes = models.TextField(blank=True, verbose_name='Observações & Auditoria')
    ai_audit = models.TextField(blank=True, verbose_name='Diagnóstico da IA')
    ai_audited_at = models.DateTimeField(null=True, blank=True, verbose_name='Auditado pela IA em')

    class Meta:
        ordering = ['-updated_at']
        verbose_name = 'Setup de Jogo'
        verbose_name_plural = 'Setups de Jogo'

    def __str__(self):
        return f'{self.user.username} · {self.game.name} ({self.title})'


class SetupScreenshot(Base):
    setup = models.ForeignKey(
        SetupProfile, on_delete=models.CASCADE, related_name='screenshots', verbose_name='Setup'
    )
    label = models.CharField(max_length=100, blank=True, verbose_name='Descrição (ex: Controle, Vídeo, Mira)')
    image = models.ImageField(upload_to=setup_screenshot_upload_path, verbose_name='Print da Configuração')

    class Meta:
        ordering = ['created_at']
        verbose_name = 'Print de Setup'
        verbose_name_plural = 'Prints de Setup'

    def __str__(self):
        return f'Print #{self.pk} — {self.setup.title}'


class Session(Base):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='gameplay_sessions', verbose_name='Jogador')
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name='sessions', verbose_name='Jogo')
    name = models.CharField(max_length=120, verbose_name='Sessão')
    weekly_focus = models.CharField(max_length=255, blank=True, verbose_name='Foco da Semana')
    notes = models.TextField(blank=True, verbose_name='Notas da Sessão')

    class Meta:
        ordering = ['-created_at']
        unique_together = ('user', 'name')
        verbose_name = 'Sessão'
        verbose_name_plural = 'Sessões'

    def __str__(self):
        return f'{self.name} — {self.game.name} ({self.user.username})'


class GunfightClip(Base):
    STATUS_CHOICES = [
        ('pendente', 'Pendente'),
        ('revisado', 'Revisado'),
    ]
    RESULT_CHOICES = [
        ('derrota', 'Derrota'),
        ('vitoria', 'Vitória'),
        ('troca', 'Trade / Parcial'),
    ]
    DISTANCE_CHOICES = [
        ('curta', 'Curta (0–15m / CQB)'),
        ('media', 'Média (15–40m)'),
        ('longa', 'Longa (40m+)'),
    ]
    ROOT_CAUSE_CHOICES = [
        ('posicionamento', 'Sem Cover / Posicionamento aberto'),
        ('decisao', 'Decisão / Ego-chall / Gestão de bala ou placa'),
        ('rotational_aa', 'Falta de Rotational Aim Assist (sem strafe)'),
        ('centering', 'Centralização (Centering) / Pré-mira ruim'),
        ('camera_break', 'Camera Break (perdeu slide/pulo)'),
        ('ads_hipfire', 'Timing ADS vs Hipfire / Sprint-to-fire'),
        ('sens_deadzone', 'Overshoot / Undershoot (sens/deadzone)'),
        ('vitoria_limpa', 'Execução limpa (Vitória)'),
        ('nao_classificado', 'Não classificado (Pendente)'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='gunfights', verbose_name='Jogador')
    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name='gunfights', verbose_name='Jogo')
    session = models.ForeignKey(
        Session, on_delete=models.SET_NULL, null=True, blank=True, related_name='gunfights', verbose_name='Sessão'
    )
    external_id = models.CharField(max_length=32, default=_short_uuid, db_index=True, verbose_name='Código')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='revisado', verbose_name='Status')
    result = models.CharField(max_length=20, choices=RESULT_CHOICES, default='derrota', verbose_name='Resultado')
    distance = models.CharField(max_length=20, choices=DISTANCE_CHOICES, default='curta', verbose_name='Distância')
    root_cause = models.CharField(
        max_length=40, choices=ROOT_CAUSE_CHOICES, default='nao_classificado', verbose_name='Causa Raiz'
    )
    weapon = models.CharField(max_length=80, blank=True, verbose_name='Arma')
    highlight = models.BooleanField(default=False, verbose_name='Highlight (Canal)')
    notes = models.TextField(blank=True, verbose_name='Análise / Observações')

    # Metadados de origem (úteis quando veio do HD externo)
    source_video_name = models.CharField(max_length=255, blank=True, verbose_name='Vídeo de Origem')
    start_sec = models.FloatField(default=0.0, verbose_name='Início (s)')
    end_sec = models.FloatField(default=15.0, verbose_name='Fim (s)')

    # Arquivos no MinIO (ou media/ local quando USE_MINIO=False)
    video_file = models.FileField(
        upload_to=clip_video_upload_path, blank=True, null=True, verbose_name='Vídeo 16:9 (.mp4)'
    )
    vertical_file = models.FileField(
        upload_to=clip_vertical_upload_path, blank=True, null=True, verbose_name='Highlight 9:16 (.mp4)'
    )
    storyboard_image = models.ImageField(
        upload_to=clip_storyboard_upload_path, blank=True, null=True, verbose_name='Storyboard (8 frames)'
    )

    class Meta:
        ordering = ['-created_at']
        unique_together = ('user', 'external_id')
        verbose_name = 'Trocação / Clipe'
        verbose_name_plural = 'Trocações / Clipes'

    def __str__(self):
        return f'[{self.external_id}] {self.game.name} · {self.get_result_display()} ({self.get_distance_display()})'

    @property
    def duration_sec(self) -> float:
        return max(0.0, round(self.end_sec - self.start_sec, 1))
