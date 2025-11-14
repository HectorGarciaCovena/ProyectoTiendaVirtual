# app_tienda/audit.py
from __future__ import annotations
from typing import Any, Mapping, Optional
from decimal import Decimal
from datetime import date, datetime
from django.http import HttpRequest
from django.utils.timezone import is_aware, make_naive
from django.utils.timezone import get_current_timezone, now

from .models import AuditLog, AuditAction


def _get_client_ip(request: HttpRequest) -> Optional[str]:
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR")


def _json_safe(obj: Any) -> Any:
    """
    Convierte obj recursivamente a algo serializable por JSON:
    - Decimal -> float
    - datetime/date -> ISO 8601 (naive, en tz actual)
    - set/tuple -> list
    - Objetos con __str__ -> str
    - dict/list anidados -> procesa cada elemento
    """
    if obj is None:
        return None
    if isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, Decimal):
        # Si prefieres string exacto: return format(obj, "f")
        return float(obj)
    if isinstance(obj, datetime):
        tz = get_current_timezone()
        dt = obj
        if is_aware(dt):
            dt = make_naive(dt, timezone=tz)
        return dt.isoformat(timespec="seconds")
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, (list, tuple, set)):
        return [_json_safe(x) for x in obj]
    if isinstance(obj, dict):
        # Asegura claves string
        return {str(k): _json_safe(v) for k, v in obj.items()}
    # Último recurso: str()
    try:
        return str(obj)
    except Exception:
        return repr(obj)


def registrar_evento(request: HttpRequest, action: str, notes: Optional[Mapping[str, Any]] = None) -> None:
    """
    Inserta un registro en AuditLog. Es segura (no rompe si falla).
    action: 'login' | 'payment' | 'export' | 'other'
    notes:  dict con datos complementarios
    """
    try:
        user = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
        AuditLog.objects.create(
            user=user,
            session_key=(getattr(request, "session", None) and request.session.session_key) or "",
            ip_address=_get_client_ip(request),
            user_agent=(request.META.get("HTTP_USER_AGENT", "") or "")[:1000],
            action=action if action in dict(AuditAction.choices) else AuditAction.OTHER,
            notes=_json_safe(dict(notes or {})),  # <<<<<< JSON seguro
            path=(getattr(request, "path", "") or "")[:500],
            method=(getattr(request, "method", "") or ""),
            created_at=now(),
        )
    except Exception:
        # No interrumpir el flujo de la vista por errores de auditoría
        pass

# Compatibilidad temporal para llamadas antiguas
def registrar_evento_legacy(request, **kwargs):
    """
    Traduce llamadas antiguas de AuditLog(..., model=, object_id=, ip=, before=, after=)
    a la API nueva registrar_evento(request, action, notes).
    """
    action = kwargs.get('action', 'other')
    notes = {
        'model': kwargs.get('model'),
        'object_id': kwargs.get('object_id'),
        'before': kwargs.get('before'),
        'after': kwargs.get('after'),
    }
    # Limpia None
    notes = {k: v for k, v in notes.items() if v is not None}
    registrar_evento(request, action, notes=notes)


