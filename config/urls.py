from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls', namespace='accounts')),
    path('whatsapp/', include('whatsapp_crm.urls', namespace='whatsapp_crm')),
    path('', lambda request: redirect('whatsapp_crm:dashboard')),
]

