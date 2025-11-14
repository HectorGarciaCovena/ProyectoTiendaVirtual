# app_tienda/templatetags/nav_active.py
from django import template
register = template.Library()

@register.simple_tag(takes_context=True)
def nav_active(context, *targets):
    """
    Devuelve 'active' si:
      - el nombre de la URL actual coincide (con o sin namespace), o
      - el path actual empieza por alguno de los prefijos '/.../'
      - coincidencia EXACTA si se usa 'exact:/ruta'
    """
    req = context.get("request")
    if not req:
        return ""

    rm = getattr(req, "resolver_match", None)
    current_name = getattr(rm, "url_name", None)
    namespaces = getattr(rm, "namespaces", []) if rm else []
    current_full = ":".join([*namespaces, current_name]) if current_name else None
    path = req.path or ""

    # 1) Coincidencia por nombre
    if current_name and current_name in targets:
        return "active"
    if current_full and current_full in targets:
        return "active"

    # 2) Coincidencia EXACTA por path: 'exact:/'
    for t in targets:
        if isinstance(t, str) and t.startswith("exact:"):
            if path == t[len("exact:"):]:
                return "active"

    # 3) Prefijo por path (ignora '/' a secas)
    for t in targets:
        if isinstance(t, str) and t.startswith("/") and len(t) > 1:
            if path.startswith(t):
                return "active"

    return ""