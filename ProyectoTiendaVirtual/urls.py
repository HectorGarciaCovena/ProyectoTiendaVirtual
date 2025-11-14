from django.contrib import admin
from django.conf.urls.static import static
from django.conf import settings
from app_tienda.views import reportes_admin
from django.urls import path, include

urlpatterns = [
    path('admin/reportes/', reportes_admin, name='reportes_admin'),  
    path('admin/', admin.site.urls),
    path('', include('app_tienda.urls')),    
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])