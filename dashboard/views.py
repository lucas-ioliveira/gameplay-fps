from collections import Counter

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from gameplay.models import Game, GunfightClip, Session

CAUSE_LABELS = dict(GunfightClip.ROOT_CAUSE_CHOICES)
CAUSE_TIPS = {
    'posicionamento': (
        'Regra da Porta (60/40): jogue colado no batente da porta, parede ou caixa — '
        'nunca entre pro meio da sala antes de derrubar o inimigo.'
    ),
    'decisao': (
        'Regra do Reset: derrubou o 1º em CQB? Não finalize na hora — recue pro cover, '
        'recarregue e passe placa antes de encarar o 2º inimigo.'
    ),
    'rotational_aa': (
        'Em toda trocação de 0–15m, mova o analógico esquerdo pro lado (strafe) '
        'enquanto atira para ativar o Rotational Aim Assist.'
    ),
    'centering': (
        'Antes de abrir qualquer porta ou esquina, mantenha a mira na altura do peito '
        'colada na quina onde o inimigo pode sair.'
    ),
    'camera_break': (
        'Quando o inimigo der slide colado em você, solte o ADS para girar em hipfire '
        'e reabra a mira assim que voltar pro corpo.'
    ),
    'ads_hipfire': (
        'Evite correr de faca ou tac-sprint perto de portas/telhados; comece em hipfire '
        'enquanto puxa o ADS de 0–5m.'
    ),
    'sens_deadzone': (
        'Revise deadzone e teste ajustar o multiplicador de ADS 1x em 0.05 para estabilizar o tracking.'
    ),
}


@login_required
def dashboard_view(request):
    game_slug = request.GET.get('game', '')
    qs = GunfightClip.objects.filter(
        user=request.user, active=True, status='revisado'
    ).select_related('game', 'session')

    if game_slug:
        qs = qs.filter(game__slug=game_slug)

    clips = list(qs)
    total = len(clips)
    wins = sum(1 for c in clips if c.result == 'vitoria')
    losses = sum(1 for c in clips if c.result == 'derrota')
    decided = wins + losses
    win_rate = round((wins / decided) * 100) if decided else 0

    cqb = [c for c in clips if c.distance == 'curta']
    cqb_wins = sum(1 for c in cqb if c.result == 'vitoria')
    cqb_losses = [c for c in cqb if c.result == 'derrota']
    cqb_decided = cqb_wins + len(cqb_losses)
    cqb_win_rate = round((cqb_wins / cqb_decided) * 100) if cqb_decided else 0

    # Ranking causas raiz em Curta Distância
    cqb_counter = Counter(c.root_cause for c in cqb_losses)
    cqb_causes = []
    for key, count in cqb_counter.most_common():
        pct = round((count / len(cqb_losses)) * 100) if cqb_losses else 0
        cqb_causes.append({
            'key': key,
            'label': CAUSE_LABELS.get(key, key),
            'count': count,
            'pct': pct,
        })

    top_villain = cqb_causes[0]['label'] if cqb_causes else '—'
    weekly_tip = (
        CAUSE_TIPS.get(cqb_causes[0]['key'], 'Continue registrando suas trocações!')
        if cqb_causes
        else 'Envie ou importe suas primeiras trocações em curta distância para gerar seu foco semanal.'
    )

    # Breakdown por distância e por jogo
    breakdown = []
    for dist_key, dist_label in GunfightClip.DISTANCE_CHOICES:
        sub = [c for c in clips if c.distance == dist_key]
        w = sum(1 for c in sub if c.result == 'vitoria')
        l = sum(1 for c in sub if c.result == 'derrota')
        d = w + l
        breakdown.append({
            'label': dist_label,
            'total': len(sub),
            'wins': w,
            'losses': l,
            'rate': round((w / d) * 100) if d else 0,
        })

    for g in Game.objects.filter(active=True):
        sub = [c for c in clips if c.game_id == g.id]
        if not sub:
            continue
        w = sum(1 for c in sub if c.result == 'vitoria')
        l = sum(1 for c in sub if c.result == 'derrota')
        d = w + l
        breakdown.append({
            'label': f'Jogo · {g.name}',
            'total': len(sub),
            'wins': w,
            'losses': l,
            'rate': round((w / d) * 100) if d else 0,
        })

    # Evolução por sessão
    sessions_data = []
    user_sessions = Session.objects.filter(user=request.user, active=True).select_related('game').order_by('created_at')
    for s in user_sessions:
        sub = [c for c in clips if c.session_id == s.id]
        if not sub:
            continue
        s_cqb = [c for c in sub if c.distance == 'curta']
        sw = sum(1 for c in s_cqb if c.result == 'vitoria')
        sl = sum(1 for c in s_cqb if c.result == 'derrota')
        sd = sw + sl
        all_w = sum(1 for c in sub if c.result == 'vitoria')
        sessions_data.append({
            'name': s.name,
            'game': s.game.name,
            'total': len(sub),
            'all_wins': all_w,
            'cqb_wins': sw,
            'cqb_losses': sl,
            'cqb_rate': round((sw / sd) * 100) if sd else 0,
        })

    highlights_count = GunfightClip.objects.filter(
        user=request.user, active=True, highlight=True
    ).count()

    context = {
        'games': Game.objects.filter(active=True),
        'selected_game': game_slug,
        'total': total,
        'wins': wins,
        'losses': losses,
        'win_rate': win_rate,
        'cqb_total': len(cqb),
        'cqb_wins': cqb_wins,
        'cqb_losses_count': len(cqb_losses),
        'cqb_win_rate': cqb_win_rate,
        'top_villain': top_villain,
        'weekly_tip': weekly_tip,
        'cqb_causes': cqb_causes,
        'breakdown': breakdown,
        'sessions_data': sessions_data,
        'highlights_count': highlights_count,
        'use_minio': settings.USE_MINIO,
    }
    return render(request, 'dashboard/index.html', context)
