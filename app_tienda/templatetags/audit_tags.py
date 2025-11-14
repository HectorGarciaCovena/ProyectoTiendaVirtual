# app_tienda/templatetags/audit_tags.py
from django import template

register = template.Library()

_LABELS = {
    "login": "Login",
    "payment": "Pago",
    "export": "Exportación",
    "other": "Otro",
    "create": "Creación",
    "update": "Actualización",
    "delete": "Eliminación",
    "signal": "SIGNAL",
}

_BADGES = {
    "login": "secondary",
    "payment": "success",
    "export": "info",
    "other": "dark",
    "create": "primary",
    "update": "warning",
    "delete": "danger",
    "signal": "secondary",
}

@register.filter
def label_action(action: str) -> str:
    """Devuelve etiqueta legible para la acción."""
    return _LABELS.get((action or "").lower(), action or "—")

@register.filter
def badge_class(action: str) -> str:
    """Devuelve clase Bootstrap para la acción."""
    return "badge bg-" + _BADGES.get((action or "").lower(), "secondary")
