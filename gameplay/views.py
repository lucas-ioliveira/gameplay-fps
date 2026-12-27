from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView

from .forms import GunfightClipForm, SetupProfileForm
from .models import Game, GunfightClip, Session, SetupProfile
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

    def form_valid(self, form):
        clip = form.save(commit=False)
        clip.user = self.request.user
        clip.status = 'pendente' if clip.root_cause == 'nao_classificado' else 'revisado'
        clip.save()
        if clip.video_file:
            generate_storyboard_for_clip(clip)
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
def highlights_view(request):
    highlights = GunfightClip.objects.filter(
        user=request.user, active=True, highlight=True
    ).select_related('game', 'session')
    return render(request, 'gameplay/highlights.html', {'highlights': highlights})


@login_required
def generate_vertical_view(request, pk):
    clip = get_object_or_404(GunfightClip, pk=pk, user=request.user)
    estilo = request.POST.get('estilo', 'blur')
    if not clip.video_file:
        messages.warning(request, 'Envie o vídeo 16:9 primeiro para gerar a versão vertical 9:16.')
        return redirect('gameplay:highlights')
    ok = generate_vertical_for_clip(clip, estilo=estilo)
    if ok:
        messages.success(request, f'Versão 9:16 ({estilo}) gerada e salva no storage!')
    else:
        messages.error(request, 'Não foi possível gerar o vídeo vertical (verifique o ffmpeg).')
    return redirect('gameplay:highlights')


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
        messages.success(self.request, 'Setup salvo com sucesso!')
        return redirect(self.success_url)
