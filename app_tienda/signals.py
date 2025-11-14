# app_tienda/signals.py
from django.db.models.signals import pre_save, post_save, post_delete
from django.dispatch import receiver
from django.forms.models import model_to_dict
from django.apps import apps

from .models import AuditLog, AuditAction
from .middleware import get_current_user, get_current_ip
from .audit import _json_safe

TRACKED_MODELS = [
    'app_tienda.Pedido',
    'app_tienda.Producto',
]

def _get_model(label):
    try:
        return apps.get_model(label)
    except Exception:
        return None

TRACKED = tuple(filter(None, (_get_model(lbl) for lbl in TRACKED_MODELS)))

def snapshot(instance):
    try:
        data = model_to_dict(instance)
        for k, v in list(data.items()):
            if hasattr(v, "read") or "InMemoryUploadedFile" in str(type(v)):
                data[k] = "<file>"
        return data
    except Exception:
        return {}

@receiver(pre_save)
def log_pre_save(sender, instance, **kwargs):
    if sender in TRACKED and instance.pk:
        try:
            prev = sender.objects.get(pk=instance.pk)
            instance.__before_snapshot = snapshot(prev)
        except sender.DoesNotExist:
            instance.__before_snapshot = None

@receiver(post_save)
def log_post_save(sender, instance, created, **kwargs):
    if sender in TRACKED:
        user = get_current_user()
        ip = get_current_ip()
        before = getattr(instance, "__before_snapshot", None)
        after = snapshot(instance)

        AuditLog.objects.create(
            user=(user if user and getattr(user, "is_authenticated", False) else None),
            action=(AuditAction.CREATE if created else AuditAction.UPDATE),  # ← NUEVO
            ip_address=ip,
            # marca de que vino por señal (sin request)
            method="SIGNAL",
            path=sender._meta.label,  # ej: "app_tienda.Pedido"
            notes=_json_safe({
                "model": sender.__name__,
                "object_id": str(instance.pk),
                "before": before,
                "after": after,
                "source": "signal",
            }),
        )

@receiver(post_delete)
def log_post_delete(sender, instance, **kwargs):
    if sender in TRACKED:
        user = get_current_user()
        ip = get_current_ip()

        AuditLog.objects.create(
            user=(user if user and getattr(user, "is_authenticated", False) else None),
            action=AuditAction.DELETE,  # ← NUEVO
            ip_address=ip,
            method="SIGNAL",
            path=sender._meta.label,
            notes=_json_safe({
                "model": sender.__name__,
                "object_id": str(instance.pk),
                "before": snapshot(instance),
                "after": None,
                "source": "signal",
            }),
        )
