from django.contrib import admin
from .models import Game, GunfightClip, Session, SetupProfile, SetupScreenshot


@admin.register(Game)
class GameAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'active')
    prepopulated_fields = {'slug': ('name',)}


class SetupScreenshotInline(admin.TabularInline):
    model = SetupScreenshot
    extra = 1


@admin.register(SetupProfile)
class SetupProfileAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'game', 'platform', 'fov', 'sensitivity', 'ai_audited_at', 'updated_at')
    list_filter = ('game', 'user')
    search_fields = ('title', 'controller', 'notes', 'ai_audit')
    inlines = [SetupScreenshotInline]


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    list_display = ('name', 'user', 'game', 'weekly_focus', 'created_at')
    list_filter = ('game', 'user')
    search_fields = ('name', 'weekly_focus')


@admin.register(GunfightClip)
class GunfightClipAdmin(admin.ModelAdmin):
    list_display = (
        'external_id', 'user', 'game', 'session', 'result', 'distance',
        'root_cause', 'weapon', 'highlight', 'status',
    )
    list_filter = ('game', 'session', 'result', 'distance', 'root_cause', 'highlight', 'status', 'user')
    search_fields = ('external_id', 'weapon', 'notes', 'source_video_name')
