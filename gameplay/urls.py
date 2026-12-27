from django.urls import path
from . import views

app_name = 'gameplay'

urlpatterns = [
    path('clips/', views.ClipListView.as_view(), name='clip_list'),
    path('clips/upload/', views.ClipUploadView.as_view(), name='clip_upload'),
    path('clips/analisar-pendentes/', views.clips_analyze_pending_view, name='clips_analyze_pending'),
    path('clips/<int:pk>/', views.ClipDetailUpdateView.as_view(), name='clip_detail'),
    path('clips/<int:pk>/analisar/', views.clip_analyze_ai_view, name='clip_analyze_ai'),
    path('clips/<int:pk>/delete/', views.clip_delete_view, name='clip_delete'),
    path('clips/<int:pk>/media/<str:kind>/', views.clip_media_view, name='clip_media'),
    path('highlights/', views.highlights_view, name='highlights'),
    path('highlights/<int:pk>/vertical/', views.generate_vertical_view, name='generate_vertical'),
    path('setups/', views.SetupListView.as_view(), name='setup_list'),
    path('setups/novo/', views.SetupCreateView.as_view(), name='setup_create'),
    path('setups/<int:pk>/', views.setup_detail_view, name='setup_detail'),
    path('setups/<int:pk>/auditar/', views.setup_audit_ai_view, name='setup_audit_ai'),
    path('setups/screenshot/<int:pk>/', views.setup_screenshot_media_view, name='setup_screenshot_media'),
    path('setups/screenshot/<int:pk>/delete/', views.setup_screenshot_delete_view, name='setup_screenshot_delete'),
]
