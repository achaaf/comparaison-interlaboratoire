from django.urls import path

from . import views


app_name = 'comparaison'

urlpatterns = [
    path('', views.login_view, name='login'),
    path('inscription/', views.signup_view, name='signup'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('profil/', views.profile_view, name='profile'),
    path('notifications/', views.notifications_view, name='notifications'),
    path('rapport/pdf/', views.export_report_pdf, name='export_report_pdf'),
    path('participant/<int:participant_id>/', views.participant_detail, name='participant_detail'),
    path('participant/<int:participant_id>/delete/', views.delete_participant, name='delete_participant'),
    path('point/<int:point_id>/delete/', views.delete_point, name='delete_point'),
]
