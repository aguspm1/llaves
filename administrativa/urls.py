from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    # Panel de administración de Django por defecto
    path('admin/', admin.site.urls),
    
    # Le decimos a Django que todo el tráfico lo maneje nuestra app "puesto"
    path('', include('puesto.urls')),
]