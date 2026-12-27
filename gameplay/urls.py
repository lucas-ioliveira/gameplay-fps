from django.urls import path
from . import views

app_name = 'gameplay'

urlpatterns = [
    path('clips/', views.ClipListView.as_view(), name='clip_list'),
    path('clips/upload/', views.ClipUploadView.as_view(), name='clip_upload'),
    path('clips/<int:pk>/', views.ClipDetailUpdateView.as_view(), name='clip_detail'),
    path('clips/<int:pk>/delete/', views.clip_delete_view, name='clip_delete'),
    path('highlights/', views.highlights_view, name='highlights'),
    path('highlights/<int:pk>/vertical/', views.generate_vertical_view, name='generate_vertical'),
    path('setups/', views.SetupListView.as_view(), name='setup_list'),
    path('setups/novo/', views.SetupCreateView.as_view(), name='setup_create'),
]
