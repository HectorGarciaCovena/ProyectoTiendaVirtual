from django.core.management.base import BaseCommand
from django.utils.timezone import now, timedelta
from app_tienda.models import AuditLog

class BaseCommand(BaseCommand):
    help = "Elimina auditorías con más de N días (default 90)."
    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=90)
    def handle(self, *args, **opts):
        cutoff = now() - timedelta(days=opts["days"])
        n = AuditLog.objects.filter(created_at__lt=cutoff).delete()[0]
        self.stdout.write(self.style.SUCCESS(f"Eliminadas: {n}"))
