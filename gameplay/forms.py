from django import forms
from .models import GunfightClip, Session, SetupProfile


class GunfightClipForm(forms.ModelForm):
    class Meta:
        model = GunfightClip
        fields = [
            'game', 'session', 'result', 'distance', 'root_cause',
            'weapon', 'highlight', 'notes', 'video_file',
        ]
        widgets = {
            'notes': forms.Textarea(attrs={'rows': 3, 'placeholder': 'O que aconteceu / o que fazer diferente?'}),
            'weapon': forms.TextInput(attrs={'placeholder': 'Ex: HAR 86, PPSh-41, AR...'}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields['session'].queryset = Session.objects.filter(user=user, active=True)


class SetupProfileForm(forms.ModelForm):
    class Meta:
        model = SetupProfile
        fields = [
            'game', 'title', 'platform', 'monitor', 'controller',
            'fov', 'sensitivity', 'ads_multiplier', 'response_curve',
            'deadzones', 'notes',
        ]
        widgets = {
            'notes': forms.Textarea(attrs={'rows': 4}),
        }
