from django.apps import AppConfig

class AppTiendaConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'app_tienda'
    verbose_name = "Tienda Virtual"

    def ready(self):
        # Importa las señales de auditoría al iniciar el servidor
        from . import signals  # noqa

