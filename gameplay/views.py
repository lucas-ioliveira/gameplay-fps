import mimetypes
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import FileResponse, Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView

from .ai_coach import analyze_clip_with_ai, audit_setup_with_ai, get_active_provider
from .forms import GunfightClipForm, SetupProfileForm
from .models import Game, GunfightClip, Session, SetupProfile, SetupScreenshot
from .services import generate_storyboard_for_clip, generate_vertical_for_clip


class ClipListView(LoginRequiredMixin, ListView):
    model = GunfightClip
    template_name = 'gameplay/clip_list.html'
    context_object_name = 'clips'
    paginate_by = 24

    def get_queryset(self):
        qs = GunfightClip.objects.filter(
            user=self.request.user, active=True
        ).select_related('game', 'session')

        game = self.request.GET.get('game')
        distance = self.request.GET.get('distance')
        result = self.request.GET.get('result')
        session = self.request.GET.get('session')
        only_video = self.request.GET.get('com_video')

        if game:
            qs = qs.filter(game__slug=game)
        if distance:
            qs = qs.filter(distance=distance)
        if result:
            qs = qs.filter(result=result)
        if session:
            qs = qs.filter(session_id=session)
        if only_video == '1':
            qs = qs.exclude(video_file='')
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['games'] = Game.objects.filter(active=True)
        ctx['sessions'] = Session.objects.filter(user=self.request.user, active=True)
        ctx['filters'] = self.request.GET
        ctx['pending_count'] = GunfightClip.objects.filter(
            user=self.request.user, active=True, status='pendente'
        ).count()
        ctx['ai_provider'] = get_active_provider()
        return ctx


class ClipDetailUpdateView(LoginRequiredMixin, UpdateView):
    model = GunfightClip
    form_class = GunfightClipForm
    template_name = 'gameplay/clip_detail.html'
    context_object_name = 'clip'

    def get_queryset(self):
        return GunfightClip.objects.filter(user=self.request.user, active=True).select_related('game', 'session')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['ai_provider'] = get_active_provider()
        return ctx

    def form_valid(self, form):
        clip = form.save(commit=False)
        clip.status = 'pendente' if clip.root_cause == 'nao_classificado' else 'revisado'
        clip.save()
        if 'video_file' in form.changed_data and clip.video_file and not clip.storyboard_image:
            generate_storyboard_for_clip(clip)
        messages.success(self.request, 'Trocação atualizada com sucesso!')
        return redirect('gameplay:clip_detail', pk=clip.pk)


class ClipUploadView(LoginRequiredMixin, CreateView):
    model = GunfightClip
    form_class = GunfightClipForm
    template_name = 'gameplay/clip_upload.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['ai_provider'] = get_active_provider()
        ctx['games'] = Game.objects.filter(active=True)
        ctx['sessions'] = Session.objects.filter(user=self.request.user, active=True)
        return ctx

    def post(self, request, *args, **kwargs):
        files = request.FILES.getlist('video_files')
        if files:
            game_id = request.POST.get('game')
            session_id = request.POST.get('session') or None
            distance = request.POST.get('distance') or 'curta'
            auto_ai = request.POST.get('auto_ai') == '1'

            game = get_object_or_404(Game, pk=game_id, active=True)
            session = (
                get_object_or_404(Session, pk=session_id, user=request.user, active=True)
                if session_id
                else None
            )

            is_ajax = request.headers.get('X-Requested-With') == 'fetch'
            created_clips = []
            ai_ok = ai_err = 0
            for f in files:
                clip = GunfightClip.objects.create(
                    user=request.user,
                    game=game,
                    session=session,
                    status='pendente',
                    result='derrota',
                    distance=distance,
                    root_cause='nao_classificado',
                    source_video_name=f.name[:255],
                    video_file=f,
                )
                generate_storyboard_for_clip(clip)
                if auto_ai and clip.storyboard_image:
                    try:
                        analyze_clip_with_ai(clip)
                        ai_ok += 1
                    except Exception:
                        ai_err += 1
                created_clips.append(clip)

            if is_ajax:
                return JsonResponse({
                    'ok': True,
                    'count': len(created_clips),
                    'ai_ok': ai_ok,
                    'ai_err': ai_err,
                    'clip_ids': [c.pk for c in created_clips],
                })

            if auto_ai:
                messages.success(
                    request,
                    f'{len(created_clips)} clipe(s) enviado(s) para o MinIO! IA ({get_active_provider()}): {ai_ok} analisado(s), {ai_err} erro(s).',
                )
            else:
                messages.success(
                    request,
                    f'{len(created_clips)} clipe(s) enviado(s) para o MinIO com storyboards prontos (status: Pendente)!',
                )

            if len(created_clips) == 1:
                return redirect('gameplay:clip_detail', pk=created_clips[0].pk)
            if session:
                return redirect(f"{reverse_lazy('gameplay:clip_list')}?session={session.pk}")
            return redirect('gameplay:clip_list')

        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        clip = form.save(commit=False)
        clip.user = self.request.user
        clip.status = 'pendente' if clip.root_cause == 'nao_classificado' else 'revisado'
        clip.save()
        if clip.video_file:
            generate_storyboard_for_clip(clip)
        if self.request.POST.get('auto_ai') == '1' and clip.storyboard_image:
            try:
                analyze_clip_with_ai(clip)
                messages.success(self.request, f'Clipe enviado e analisado com IA ({get_active_provider()})!')
            except Exception as exc:
                messages.warning(self.request, f'Clipe enviado, mas a IA falhou: {exc}')
        else:
            messages.success(self.request, 'Clipe enviado para o storage com sucesso!')
        return redirect('gameplay:clip_detail', pk=clip.pk)


@login_required
def clip_delete_view(request, pk):
    clip = get_object_or_404(GunfightClip, pk=pk, user=request.user)
    if request.method == 'POST':
        clip.delete()
        messages.info(request, 'Trocação removida.')
        return redirect('gameplay:clip_list')
    return redirect('gameplay:clip_detail', pk=pk)


@login_required
def clip_media_view(request, pk, kind):
    """Serve mídia privada do usuário direto do MinIO/storage com suporte a HTTP Range (vídeo)."""
    clip = get_object_or_404(GunfightClip, pk=pk, user=request.user)
    field_map = {
        'video': clip.video_file,
        'vertical': clip.vertical_file,
        'storyboard': clip.storyboard_image,
    }
    file_field = field_map.get(kind)
    if not file_field:
        raise Http404('Mídia não encontrada')

    content_type, _ = mimetypes.guess_type(file_field.name)
    content_type = content_type or ('image/jpeg' if kind == 'storyboard' else 'video/mp4')
    file_size = file_field.size

    range_header = request.META.get('HTTP_RANGE', '')
    range_match = re.match(r'bytes=(\d+)-(\d*)', range_header)

    if range_match:
        start = int(range_match.group(1))
        end = int(range_match.group(2)) if range_match.group(2) else file_size - 1
        end = min(end, file_size - 1)
        length = max(0, end - start + 1)

        def chunk_iter(f_obj, offset, total_len, chunk_size=262144):
            with f_obj.open('rb') as fp:
                fp.seek(offset)
                rem = total_len
                while rem > 0:
                    data = fp.read(min(chunk_size, rem))
                    if not data:
                        break
                    yield data
                    rem -= len(data)

        resp = StreamingHttpResponse(
            chunk_iter(file_field, start, length),
            status=206,
            content_type=content_type,
        )
        resp['Content-Range'] = f'bytes {start}-{end}/{file_size}'
        resp['Content-Length'] = str(length)
        resp['Accept-Ranges'] = 'bytes'
        return resp

    resp = FileResponse(file_field.open('rb'), content_type=content_type)
    resp['Content-Length'] = str(file_size)
    resp['Accept-Ranges'] = 'bytes'
    if request.GET.get('download') == '1':
        fname = file_field.name.split('/')[-1]
        resp['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@login_required
def highlights_view(request):
    base_qs = GunfightClip.objects.filter(
        user=request.user, active=True, highlight=True
    ).select_related('game', 'session')

    game_slug = (request.GET.get('game') or '').strip()
    session_id = (request.GET.get('session') or '').strip()
    fmt = (request.GET.get('formato') or '').strip()
    q = (request.GET.get('q') or '').strip()

    qs = base_qs
    if game_slug:
        qs = qs.filter(game__slug=game_slug)
    if session_id == 'none':
        qs = qs.filter(session__isnull=True)
    elif session_id.isdigit():
        qs = qs.filter(session_id=int(session_id))
    if fmt == 'vertical_ok':
        qs = qs.exclude(vertical_file='')
    elif fmt == 'vertical_missing':
        qs = qs.filter(vertical_file='').exclude(video_file='')
    elif fmt == 'video_ok':
        qs = qs.exclude(video_file='')
    if q:
        from django.db.models import Q
        qs = qs.filter(
            Q(weapon__icontains=q)
            | Q(notes__icontains=q)
            | Q(external_id__icontains=q)
            | Q(session__name__icontains=q)
        )

    # Ordena por sessão mais recente primeiro, depois clipes mais recentes
    clips = list(qs.order_by('-session__created_at', '-session_id', '-created_at', '-pk'))

    # Agrupa por sessão preservando ordem cronológica reversa
    groups_map = {}
    for clip in clips:
        key = clip.session_id or 0
        if key not in groups_map:
            groups_map[key] = {
                'key': key,
                'session': clip.session,
                'title': clip.session.name if clip.session else 'Sem sessão vinculada',
                'game_name': clip.session.game.name if clip.session else clip.game.name,
                'weekly_focus': clip.session.weekly_focus if clip.session else '',
                'clips': [],
                'ready_16x9': 0,
                'ready_9x16': 0,
            }
        grp = groups_map[key]
        grp['clips'].append(clip)
        if clip.video_file:
            grp['ready_16x9'] += 1
        if clip.vertical_file:
            grp['ready_9x16'] += 1

    # Coloca "Sem sessão vinculada" no final, mantendo sessões mais recentes no topo
    session_groups = [g for k, g in groups_map.items() if k != 0]
    if 0 in groups_map:
        session_groups.append(groups_map[0])

    # Metadados de filtros (apenas sessões que possuem ao menos 1 highlight)
    all_highlights = list(base_qs)
    session_ids_with_hl = {c.session_id for c in all_highlights if c.session_id}
    sessions_with_hl = list(
        Session.objects.filter(pk__in=session_ids_with_hl, user=request.user, active=True)
        .select_related('game')
        .order_by('-created_at', '-pk')
    )

    total_count = len(clips)
    ready_16x9 = sum(1 for c in clips if c.video_file)
    ready_9x16 = sum(1 for c in clips if c.vertical_file)

    context = {
        'highlights': clips,
        'session_groups': session_groups,
        'games': Game.objects.filter(active=True),
        'sessions': sessions_with_hl,
        'filters': {
            'game': game_slug,
            'session': session_id,
            'formato': fmt,
            'q': q,
        },
        'has_filters': any([game_slug, session_id, fmt, q]),
        'stats': {
            'total': total_count,
            'all_total': len(all_highlights),
            'sessions_count': len(session_groups),
            'ready_16x9': ready_16x9,
            'ready_9x16': ready_9x16,
            'missing_9x16': max(0, ready_16x9 - ready_9x16),
        },
    }
    return render(request, 'gameplay/highlights.html', context)


@login_required
def generate_vertical_view(request, pk):
    clip = get_object_or_404(GunfightClip, pk=pk, user=request.user)
    estilo = request.POST.get('estilo', 'blur')
    next_url = request.POST.get('next') or ''
    redirect_target = next_url if next_url.startswith('/') else 'gameplay:highlights'
    if not clip.video_file:
        messages.warning(request, 'Envie o vídeo 16:9 primeiro para gerar a versão vertical 9:16.')
        return redirect(redirect_target)
    ok = generate_vertical_for_clip(clip, estilo=estilo)
    if ok:
        messages.success(request, f'Versão 9:16 ({estilo}) gerada e salva no storage!')
    else:
        messages.error(request, 'Não foi possível gerar o vídeo vertical (verifique o ffmpeg).')
    return redirect(redirect_target)


class SetupListView(LoginRequiredMixin, ListView):
    model = SetupProfile
    template_name = 'gameplay/setup_list.html'
    context_object_name = 'setups'

    def get_queryset(self):
        return SetupProfile.objects.filter(user=self.request.user, active=True).select_related('game')


class SetupCreateView(LoginRequiredMixin, CreateView):
    model = SetupProfile
    form_class = SetupProfileForm
    template_name = 'gameplay/setup_form.html'
    success_url = reverse_lazy('gameplay:setup_list')

    def form_valid(self, form):
        obj = form.save(commit=False)
        obj.user = self.request.user
        obj.save()
        for img in self.request.FILES.getlist('screenshots'):
            SetupScreenshot.objects.create(setup=obj, label=img.name[:80], image=img)
        messages.success(self.request, 'Setup salvo! Agora você pode clicar em Auditar Setup com IA.')
        return redirect('gameplay:setup_detail', pk=obj.pk)


@login_required
def setup_detail_view(request, pk):
    setup = get_object_or_404(SetupProfile, pk=pk, user=request.user, active=True)
    if request.method == 'POST':
        if request.POST.get('action') == 'upload_prints':
            files = request.FILES.getlist('screenshots')
            label = (request.POST.get('label') or '').strip()
            for img in files:
                SetupScreenshot.objects.create(
                    setup=setup,
                    label=label or img.name[:80],
                    image=img,
                )
            if files:
                messages.success(request, f'{len(files)} print(s) anexado(s) ao setup!')
            return redirect('gameplay:setup_detail', pk=setup.pk)

        form = SetupProfileForm(request.POST, instance=setup)
        if form.is_valid():
            form.save()
            messages.success(request, 'Setup atualizado com sucesso!')
            return redirect('gameplay:setup_detail', pk=setup.pk)
    else:
        form = SetupProfileForm(instance=setup)

    return render(
        request,
        'gameplay/setup_detail.html',
        {
            'setup': setup,
            'form': form,
            'screenshots': setup.screenshots.filter(active=True),
            'ai_provider': get_active_provider(),
        },
    )


@login_required
def setup_audit_ai_view(request, pk):
    setup = get_object_or_404(SetupProfile, pk=pk, user=request.user, active=True)
    if request.method == 'POST':
        try:
            audit_setup_with_ai(setup)
            messages.success(request, f'Auditoria de setup concluída via {get_active_provider()}!')
        except Exception as exc:
            messages.error(request, f'Erro na auditoria com IA: {exc}')
    return redirect('gameplay:setup_detail', pk=setup.pk)


@login_required
def setup_screenshot_media_view(request, pk):
    shot = get_object_or_404(SetupScreenshot, pk=pk, setup__user=request.user, active=True)
    if not shot.image:
        raise Http404('Imagem não encontrada')
    content_type, _ = mimetypes.guess_type(shot.image.name)
    return FileResponse(shot.image.open('rb'), content_type=content_type or 'image/jpeg')


@login_required
def setup_screenshot_delete_view(request, pk):
    shot = get_object_or_404(SetupScreenshot, pk=pk, setup__user=request.user)
    setup_pk = shot.setup_id
    if request.method == 'POST':
        shot.delete()
        messages.info(request, 'Print removido.')
    return redirect('gameplay:setup_detail', pk=setup_pk)


@login_required
def clip_analyze_ai_view(request, pk):
    clip = get_object_or_404(GunfightClip, pk=pk, user=request.user, active=True)
    if request.method == 'POST':
        try:
            if not clip.storyboard_image and clip.video_file:
                generate_storyboard_for_clip(clip)
            analyze_clip_with_ai(clip)
            messages.success(request, f'Trocação analisada pela IA ({get_active_provider()})!')
        except Exception as exc:
            messages.error(request, f'Erro ao analisar com IA: {exc}')
    return redirect('gameplay:clip_detail', pk=clip.pk)


@login_required
def clips_analyze_pending_view(request):
    if request.method == 'POST':
        pending = list(
            GunfightClip.objects.filter(
                user=request.user, active=True, status='pendente'
            ).exclude(storyboard_image='')[:5]
        )
        ok = errs = 0
        for clip in pending:
            try:
                analyze_clip_with_ai(clip)
                ok += 1
            except Exception:
                errs += 1
        messages.success(
            request,
            f'Lote IA ({get_active_provider()}): {ok} analisado(s), {errs} erro(s).',
        )
    return redirect('gameplay:clip_list')
