from django.contrib import admin
from .models import Usuario, Oficina, Autorizado, Llave, RegistroMovimiento

# Registramos tus modelos para que aparezcan en el panel
admin.site.register(Usuario)
admin.site.register(Oficina)
admin.site.register(Autorizado)
admin.site.register(Llave)
admin.site.register(RegistroMovimiento)