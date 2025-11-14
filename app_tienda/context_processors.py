from datetime import datetime
from django.db.models import Sum
from django.db.models.functions import Coalesce
from .models import CarritoItem, Pedido, EstadoPedido

def year_context(request):
    return {'year': datetime.now().year}

def cart_summary(request):
    """
    cart_count para el badge:
    - Autenticado: número de FILAS en el carrito (productos distintos).
      Usamos el valor de sesión si existe; si no, lo calculamos y lo guardamos.
    - Anónimo: len del dict en sesión si lo usas; si no, 'cart_count' de sesión.
    """
    if request.user.is_authenticated:
        sess_val = request.session.get('cart_count', None)
        if sess_val is not None:
            try:
                count = max(int(sess_val), 0)
            except Exception:
                count = 0
        else:
            count = CarritoItem.objects.filter(
                carrito__usuario=request.user
            ).count()
            request.session['cart_count'] = int(count)
            request.session.modified = True
        return {'cart_count': int(count)}

    cart = request.session.get('cart', {})
    try:
        if isinstance(cart, dict):
            count = len(cart)  # productos distintos en anónimo
        else:
            count = int(request.session.get('cart_count', 0))
    except Exception:
        count = int(request.session.get('cart_count', 0))
    return {'cart_count': max(count, 0)}

def reservas_summary(request):
    if not request.user.is_authenticated:
        return {'reservas_count': 0}
    pendientes = Pedido.objects.filter(
        usuario=request.user,
        estado=EstadoPedido.PENDIENTE
    ).count()
    return {'reservas_count': int(pendientes)}

def cart_events(request):
    """Evento one–shot para que el JS oculte el badge tras limpiar el carrito."""
    cleared = bool(request.session.pop('cart_cleared', False))
    return {'cart_cleared': cleared}