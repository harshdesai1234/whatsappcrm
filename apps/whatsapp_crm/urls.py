from django.urls import path
from whatsapp_crm import views

app_name = 'whatsapp_crm'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('webhook/', views.whatsapp_webhook, name='webhook'),
    path('api/generate-draft/', views.api_generate_draft, name='api_generate_draft'),
    path('api/send-message/', views.api_send_message, name='api_send_message'),
    path('api/lead-messages/', views.api_lead_messages, name='api_lead_messages'),
    path('api/save-config/', views.api_save_config, name='api_save_config'),
    path('api/summarize-notes/', views.api_summarize_notes, name='api_summarize_notes'),
    path('api/create-campaign/', views.api_create_campaign, name='api_create_campaign'),
    path('api/embedded-signup/', views.api_embedded_signup, name='api_embedded_signup'),
    path('api/send-otp/', views.api_send_otp, name='api_send_otp'),
    path('api/mark-won/', views.api_mark_won, name='api_mark_won'),
]

