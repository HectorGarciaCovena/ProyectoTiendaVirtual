import io
import json
import requests
from datetime import timedelta, date

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.http import (
    JsonResponse, HttpResponse, FileResponse, HttpResponseNotAllowed
)
from django.urls import reverse
from django.db.models import Sum, Count, Q
from django.utils.timezone import now
from django.utils.dateparse import parse_date
from django.utils import timezone
from django.views.decorators.http import require_GET

import xlsxwriter
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet

from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import (
    Usuario, Producto, Categoria, Carrito, CarritoItem, Pedido, PedidoItem,
    EstadoPago, EstadoPedido, MetodoPago, Slider, ProcesoElaboracion, AuditLog
)
from .serializers import CategoriaSerializer, ProductoSerializer, UsuarioSerializer
from .forms import RegistroForm, PerfilUsuarioForm
from .utils import (
    enviar_notificaciones_pedido,
    enviar_notificacion_confirmacion_pago,
    get_paypal_access_token,
    crear_alerta_admin,
    AlertaAdmin
)

# decoradores útiles de Django
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt

# Auditoría
from .audit import registrar_evento


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _cart_count_for_user(user) -> int:
    """Número de FILAS en el carrito (productos distintos)."""
    if not user.is_authenticated:
        return 0
    return int(CarritoItem.objects.filter(carrito__usuario=user).count())


def _sync_cart_count_session(request):
    """Guarda en sesión el total de unidades en el carrito del usuario."""
    total = 0
    if request.user.is_authenticated:
        try:
            carrito = Carrito.objects.get(usuario=request.user)
            total = CarritoItem.objects.filter(carrito=carrito).aggregate(
                total=Sum('cantidad')
            )['total'] or 0
        except Carrito.DoesNotExist:
            total = 0
    request.session['cart_count'] = int(total)
    return int(total)


def _cart_total_for_user(user) -> float:
    qs = CarritoItem.objects.filter(carrito__usuario=user).select_related("producto")
    return float(sum((it.cantidad or 0) * float(it.producto.precio_unitario) for it in qs))


# ---------------------------------------------------------------------------
# Públicas
# ---------------------------------------------------------------------------

def home(request):
    sliders = Slider.objects.filter(es_visible=True).order_by('orden')
    categorias = Categoria.objects.filter(es_visible=True)
    return render(request, 'app_tienda/home.html', {
        'sliders': sliders,
        'categorias': categorias
    })


def productos_redirect(request):
    primera = Categoria.objects.filter(es_visible=True).order_by('id').first()
    if primera:
        return redirect('productos_por_categoria', categoria_id=primera.id)
    return render(request, 'app_tienda/sin_categorias.html')


def productos_por_categoria(request, categoria_id):
    categorias = list(Categoria.objects.filter(es_visible=True))
    actual = get_object_or_404(Categoria, id=categoria_id)
    productos = actual.producto_set.filter(es_activo=True)

    actual_index = categorias.index(actual)
    anterior = categorias[actual_index - 1].id if actual_index > 0 else None
    siguiente = categorias[actual_index + 1].id if actual_index < len(categorias) - 1 else None

    return render(request, 'app_tienda/productos_categoria.html', {
        'categoria': actual,
        'productos': productos,
        'anterior': anterior,
        'siguiente': siguiente,
    })


# ---------------------------------------------------------------------------
# Autenticación / Perfil (con auditoría)
# ---------------------------------------------------------------------------

def login_view(request):
    if request.method == 'POST':
        email = request.POST['email']
        password = request.POST['password']
        usuario = authenticate(request, email=email, password=password)
        if usuario is not None:
            login(request, usuario)
            _sync_cart_count_session(request)  # badge correcto tras login
            # Auditoría: login exitoso
            registrar_evento(request, 'login', notes={'email': email})
            return redirect('home')
        else:
            # Auditoría: intento fallido
            registrar_evento(request, 'other', notes={'event': 'login_failed', 'email': email})
            messages.error(request, 'Credenciales incorrectas')
    return render(request, 'app_tienda/login.html')


def logout_view(request):
    # Limpia badge al salir
    request.session['cart_count'] = 0
    request.session['cart_cleared'] = True
    request.session.modified = True
    # Auditoría: logout
    registrar_evento(request, 'other', notes={'event': 'logout'})
    logout(request)
    return redirect('home')


def registro_view(request):
    if request.method == 'POST':
        form = RegistroForm(request.POST)
        if form.is_valid():
            user = form.save(commit=False)
            # Guarda fecha de aceptación de términos
            if form.cleaned_data.get("acepta_politicas"):
                user.accepted_terms_at = timezone.now()
            user.save()
            # Auditoría: registro de cuenta
            registrar_evento(request, 'other', notes={'event': 'register', 'user_id': user.id, 'email': user.email})
            messages.success(request, '¡Tu cuenta ha sido creada exitosamente! Ahora puedes iniciar sesión.')
            return redirect('login')
        else:
            messages.error(request, 'Por favor corrige los errores en el formulario.')
    else:
        form = RegistroForm()
    return render(request, 'app_tienda/registro.html', {'form': form})


@login_required
def perfil_usuario(request):
    usuario = request.user
    if request.method == 'POST':
        form = PerfilUsuarioForm(request.POST, request.FILES, instance=usuario)
        if form.is_valid():
            form.save()
            # Auditoría: actualización de perfil
            registrar_evento(request, 'other', notes={'event': 'profile_update'})
            messages.success(request, '¡Tu perfil ha sido actualizado!')
            return redirect('perfil_usuario')
        else:
            messages.error(request, 'Por favor, corrige los errores del formulario.')
    else:
        form = PerfilUsuarioForm(instance=usuario)
    return render(request, 'app_tienda/perfil_usuario.html', {'form': form})


# ---------------------------------------------------------------------------
# API públicas
# ---------------------------------------------------------------------------

@api_view(['GET'])
def api_categorias(request):
    categorias = Categoria.objects.filter(es_visible=True)
    serializer = CategoriaSerializer(categorias, many=True)
    return Response(serializer.data)


@api_view(['GET'])
def api_productos(request):
    productos = Producto.objects.filter(es_activo=True)
    serializer = ProductoSerializer(productos, many=True)
    return Response(serializer.data)


@api_view(['GET'])
def api_usuario_detalle(request, id):
    try:
        usuario = Usuario.objects.get(id=id)
        serializer = UsuarioSerializer(usuario)
        return Response(serializer.data)
    except Usuario.DoesNotExist:
        return Response({'error': 'Usuario no encontrado'}, status=404)


# ---------------------------------------------------------------------------
# Contenido informativo
# ---------------------------------------------------------------------------

def quienes_somos_view(request):
    procesos = ProcesoElaboracion.objects.all().order_by('-fecha_creacion')
    return render(request, 'app_tienda/quienes_somos.html', {'procesos': procesos})


def privacy_view(request):
    return render(request, "legal/privacy.html")


def terms_view(request):
    return render(request, "legal/terms.html")


# ---------------------------------------------------------------------------
# Carrito (con auditoría)
# ---------------------------------------------------------------------------

@login_required
def ver_carrito(request):
    carrito, _ = Carrito.objects.get_or_create(usuario=request.user)
    items = carrito.items.select_related('producto')
    total = sum(item.subtotal() for item in items)
    return render(request, 'app_tienda/ver_carrito.html', {'items': items, 'total': total})


@login_required
def agregar_al_carrito(request, producto_id):
    """Agrega 1 unidad (o la indicada) del producto al carrito via POST."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    producto = get_object_or_404(Producto, id=producto_id)

    # Bloquea si no está disponible para la venta
    if not getattr(producto, "disponible_para_venta", True) or not producto.es_activo:
        msg = "Este producto está agotado o no disponible."
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": msg}, status=400)
        messages.error(request, msg)
        return redirect(request.META.get("HTTP_REFERER", "ver_carrito"))

    # Cantidad (por defecto 1)
    try:
        cantidad = int(request.POST.get("cantidad", "1"))
    except ValueError:
        cantidad = 1
    cantidad = max(1, min(cantidad, 99))

    carrito, _ = Carrito.objects.get_or_create(usuario=request.user)
    item, created = CarritoItem.objects.get_or_create(
        carrito=carrito, producto=producto, defaults={"cantidad": cantidad}
    )
    if not created:
        item.cantidad = (item.cantidad or 0) + cantidad
        item.cantidad = min(item.cantidad, 99)
        item.save()

    total_unidades = _sync_cart_count_session(request)

    # Auditoría: agregar al carrito (incluye nombre)
    registrar_evento(
        request, 'other',
        notes={
            'event': 'cart_add',
            'producto_id': producto.id,
            'producto': producto.nombre,  # <= nombre
            'cantidad': cantidad,
            'item_id': item.id
        }
    )

    # Respuesta AJAX
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({
            "ok": True,
            "message": "Producto agregado al carrito.",
            "cart_count": total_unidades,
            "cantidad": item.cantidad,
            "item_id": item.id
        })

    # Navegación normal
    messages.success(request, "Producto añadido al carrito.")
    return redirect(request.META.get("HTTP_REFERER", "ver_carrito"))


@login_required
def actualizar_cantidad(request, item_id):
    """Actualizar cantidad NO debe cambiar el badge (solo filas)."""
    item = get_object_or_404(CarritoItem, id=item_id, carrito__usuario=request.user)
    if request.method == 'POST':
        try:
            nueva_cantidad = int(request.POST.get('cantidad', 1))
        except (TypeError, ValueError):
            nueva_cantidad = 1

        removed = False
        if nueva_cantidad > 0:
            item.cantidad = nueva_cantidad
            item.save()
            mensaje = "Cantidad actualizada correctamente."
            line_subtotal = f"{(item.cantidad * item.producto.precio_unitario):.2f}"
            # Auditoría: actualizar cantidad (incluye nombre)
            registrar_evento(
                request, 'other',
                notes={
                    'event': 'cart_update',
                    'item_id': item.id,
                    'producto': item.producto.nombre,  # <= nombre
                    'cantidad': nueva_cantidad
                }
            )
        else:
            removed = True
            # Guarda datos antes de borrar
            item_id_int = item.id
            nombre_prod = item.producto.nombre  # <= nombre antes de delete
            item.delete()
            mensaje = "Producto eliminado del carrito."
            line_subtotal = "0.00"
            _sync_cart_count_session(request)
            # Auditoría: eliminar del carrito (incluye nombre)
            registrar_evento(
                request, 'other',
                notes={
                    'event': 'cart_remove',
                    'removed_item_id': item_id_int,
                    'producto': nombre_prod  # <= nombre
                }
            )

        total = _cart_total_for_user(request.user)

        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({
                "ok": True,
                "message": mensaje,
                "cart_count": request.session.get('cart_count', _cart_count_for_user(request.user)),
                "cart_total": f"{total:.2f}",
                "item_id": int(item_id),
                "line_subtotal": line_subtotal,
                "removed": removed,
                "cantidad": max(nueva_cantidad, 0),
            })

        messages.success(request, mensaje)
        return redirect('ver_carrito')
    return redirect('ver_carrito')


@login_required
def quitar_del_carrito(request, item_id):
    """Quitar SÍ debe cambiar el badge y remover la fila en tiempo real."""
    item = get_object_or_404(CarritoItem, id=item_id, carrito__usuario=request.user)
    # Captura antes de eliminar
    item_id_int = item.id
    nombre_prod = item.producto.nombre  # <= nombre antes de delete
    item.delete()
    _sync_cart_count_session(request)
    total = _cart_total_for_user(request.user)

    # Auditoría: eliminar del carrito (incluye nombre)
    registrar_evento(
        request, 'other',
        notes={
            'event': 'cart_remove',
            'removed_item_id': item_id_int,
            'producto': nombre_prod  # <= nombre
        }
    )

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            "ok": True,
            "message": "Producto eliminado del carrito.",
            "cart_count": request.session['cart_count'],
            "cart_total": f"{total:.2f}",
            "removed_item_id": int(item_id),
            "removed": True,
        })

    messages.success(request, "Producto eliminado del carrito.")
    return redirect('ver_carrito')

# ---------------------------------------------------------------------------
# Pedidos / Pagos (con auditoría)
# ---------------------------------------------------------------------------

@login_required
def confirmar_pedido(request):
    usuario = request.user
    carrito = get_object_or_404(Carrito, usuario=usuario)
    items = carrito.items.select_related('producto')

    if not items.exists():
        messages.error(request, "Tu carrito está vacío.")
        return redirect('ver_carrito')

    metodo = (request.POST.get('metodo_pago') or '').strip()
    metodos_validos = ['online', 'tarjeta', 'contra_entrega', 'transferencia']
    if metodo not in metodos_validos:
        messages.error(request, "Selecciona un método de pago válido.")
        return redirect('ver_carrito')

    pedido = Pedido.objects.create(
        usuario=usuario,
        estado=EstadoPedido.PENDIENTE,
        metodo_pago=metodo,
        estado_pago=EstadoPago.PENDIENTE,
        total=sum(item.subtotal() for item in items)
    )

    for item in items:
        PedidoItem.objects.create(
            pedido=pedido,
            producto=item.producto,
            cantidad=item.cantidad,
            precio_unitario=item.producto.precio_unitario
        )

    # Auditoría
    registrar_evento(request, 'other', notes={
        'event': 'order_create',
        'pedido_id': pedido.id,
        'metodo': metodo,
        'total': float(pedido.total),
        'items': [
            {'producto': it.producto.nombre, 'cantidad': int(it.cantidad or 0),
             'precio': float(it.producto.precio_unitario)}
            for it in items
        ],
    })

    # Alerta interna: pedido/reserva creado
    crear_alerta_admin(pedido, 'pedido_creado', detalle="Pedido/reserva creado desde confirmar_pedido()")


    if metodo == 'online':
        request.session['pedido_id'] = pedido.id
        request.session.modified = True
        return redirect('iniciar_pago_paypal', pedido_id=pedido.id)

    carrito.items.all().delete()
    request.session['cart_count'] = 0
    request.session['cart_cleared'] = True
    request.session.modified = True

    enviar_notificaciones_pedido(pedido, usuario)
    messages.success(request, "Reserva generada correctamente. Esperamos tu pago.")
    return redirect('mis_reservas')


@login_required
def cancelar_reserva(request, pedido_id):
    pedido = get_object_or_404(Pedido, id=pedido_id, usuario=request.user)

    if request.method != 'POST':
        return redirect('mis_reservas')

    if pedido.estado != EstadoPedido.PENDIENTE:
        messages.warning(request, "Esa reserva ya no está pendiente, no se puede cancelar aquí.")
        return redirect('mis_reservas')

    if pedido.estado_pago == EstadoPago.EXITOSO:
        messages.error(request, "Esa reserva ya fue pagada. Contáctanos para gestionar la cancelación.")
        return redirect('mis_reservas')

    antes = {'estado': pedido.estado, 'estado_pago': pedido.estado_pago}
    pedido.estado = EstadoPedido.CANCELADO
    pedido.estado_pago = EstadoPago.FALLIDO
    crear_alerta_admin(pedido, 'reserva_cancelada', detalle="Cancelado por el usuario en mis_reservas")
    pedido.save()

    # Auditoría
    registrar_evento(request, 'other', notes={
        'event': 'reservation_cancel',
        'pedido_id': pedido.id,
        'before': antes,
        'after': {'estado': pedido.estado, 'estado_pago': pedido.estado_pago}
    })

    messages.success(request, f"Reserva #{pedido.id} cancelada. Te enviamos la confirmación a tu correo.")
    return redirect('mis_reservas')


@login_required
def iniciar_pago_paypal(request, pedido_id):
    """
    Crea una orden en PayPal para el pedido y redirige al approve_url.
    - Guarda en session el 'pedido_id' para continuar el flujo.
    - Si PayPal devuelve 'id', lo guarda en Pedido.transaction_id (ORDER ID).
    """
    pedido = get_object_or_404(Pedido, id=pedido_id, usuario=request.user)
    access_token = get_paypal_access_token()

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {access_token}",
    }

    total = float(pedido.total)
    body = {
        "intent": "CAPTURE",
        "purchase_units": [{
            "amount": {"currency_code": "USD", "value": f"{total:.2f}"}
        }],
        "application_context": {
            "return_url": request.build_absolute_uri(reverse('paypal_success')),
            "cancel_url": request.build_absolute_uri(reverse('paypal_cancel')),
        },
    }

    resp = requests.post(
        "https://api-m.sandbox.paypal.com/v2/checkout/orders",
        json=body,
        headers=headers,
        timeout=30,
    )
    data = resp.json()

    # ⬇️ Guardar el ORDER ID si PayPal lo devuelve (no rompe tests si no viene)
    try:
        order_id = data.get("id")
        if order_id:
            pedido.transaction_id = order_id
            pedido.metodo_pago = MetodoPago.ONLINE
            pedido.save(update_fields=["transaction_id", "metodo_pago"])
    except Exception as exc:
        # No detenemos el flujo por un fallo al persistir el ID
        print(f"[WARN] No se pudo guardar PayPal order_id en pedido #{pedido.id}: {exc}")

    # Buscar el enlace de aprobación
    approve_url = next(
        (link.get("href") for link in data.get("links", []) if link.get("rel") == "approve"),
        None,
    )
    if approve_url:
        # Auditoría: orden creada en PayPal
        registrar_evento(request, 'payment', notes={
            'event': 'paypal_order_created',
            'pedido_id': pedido.id,
            'amount': total,
            'order_id': order_id or '',
        })
        request.session['pedido_id'] = pedido.id
        request.session.modified = True
        return redirect(approve_url)

    # Auditoría: error al crear orden en PayPal
    registrar_evento(request, 'payment', notes={
        'event': 'paypal_create_error',
        'pedido_id': pedido.id,
        'response': data,
        'status_code': resp.status_code,
    })
    messages.error(request, "No se pudo conectar con PayPal. Inténtalo de nuevo.")
    return redirect('ver_carrito')


@login_required
def paypal_success(request):
    """
    Vuelta desde PayPal:
    - Intenta capturar la orden si viene el 'token' (que suele ser el ORDER ID).
    - Si la captura es COMPLETED, marca pago 'EXITOSO' y estado 'PAGADO'.
    - Si no hay token o falla la captura, mantiene lógica actual (marca pagado)
      para no romper la UX, pero registra auditoría y guarda ID si es posible.
    """
    pedido_id = request.session.get('pedido_id')
    if not pedido_id:
        messages.info(request, "No se encontró un pedido en curso.")
        return redirect('home')

    pedido = get_object_or_404(Pedido, id=pedido_id, usuario=request.user)

    # PayPal suele enviarte ?token=<ORDER_ID> en la URL de retorno
    order_id = request.GET.get("token") or pedido.transaction_id

    capture_ok = False
    capture_id = None
    status_text = None

    if order_id:
        try:
            access_token = get_paypal_access_token()
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {access_token}",
            }
            # Capturar la orden (si ya fue capturada, PayPal devolverá el estado correspondiente)
            cap_resp = requests.post(
                f"https://api-m.sandbox.paypal.com/v2/checkout/orders/{order_id}/capture",
                headers=headers,
                timeout=30,
            )
            cap_data = cap_resp.json()

            # Extraer estado e ID de la captura (si existe)
            status_text = cap_data.get("status")
            try:
                pu = cap_data.get("purchase_units", [])[0]
                pays = pu.get("payments", {})
                captures = pays.get("captures", [])
                capture_id = captures[0].get("id") if captures else None
            except Exception:
                capture_id = None

            # Si devuelve COMPLETED lo consideramos exitoso
            if status_text == "COMPLETED":
                capture_ok = True
                pedido.estado_pago = EstadoPago.EXITOSO
                pedido.estado = EstadoPedido.PAGADO
                pedido.metodo_pago = MetodoPago.ONLINE
                # Prefiere guardar el capture_id si existe; si no, conserva el order_id
                if capture_id:
                    pedido.transaction_id = capture_id
                elif order_id and not pedido.transaction_id:
                    pedido.transaction_id = order_id
                pedido.save(update_fields=["estado_pago", "estado", "metodo_pago", "transaction_id"])

            # Auditoría de la captura (éxito o no)
            registrar_evento(request, 'payment', notes={
                'event': 'paypal_capture_result',
                'pedido_id': pedido.id,
                'order_id': order_id,
                'capture_id': capture_id or '',
                'status': status_text or '',
                'raw': cap_data,
                'status_code': cap_resp.status_code,
            })

        except Exception as exc:
            registrar_evento(request, 'payment', notes={
                'event': 'paypal_capture_error',
                'pedido_id': pedido.id,
                'order_id': order_id,
                'error': str(exc),
            })
            print(f"[WARN] Error capturando PayPal order {order_id}: {exc}")

    # Fallback: si no pudimos capturar, mantenemos tu comportamiento actual
    if not capture_ok:
        pedido.estado = EstadoPedido.PAGADO
        pedido.estado_pago = EstadoPago.EXITOSO
        pedido.metodo_pago = MetodoPago.ONLINE
        # al menos guarda el order_id si no lo teníamos
        if order_id and not pedido.transaction_id:
            try:
                pedido.transaction_id = order_id
            except Exception:
                pass
        pedido.save()

    # Limpiar carrito y sesión
    try:
        carrito = Carrito.objects.get(usuario=request.user)
        carrito.items.all().delete()
    except Carrito.DoesNotExist:
        pass

    request.session['cart_count'] = 0
    request.session['cart_cleared'] = True
    request.session.pop('pedido_id', None)
    request.session.modified = True

    # Notificación + auditoría final
    enviar_notificacion_confirmacion_pago(pedido)
    # Alerta interna: pago exitoso
    crear_alerta_admin(pedido, 'pago_exitoso', detalle=f"Transacción: {pedido.transaction_id or '-'}")
    messages.success(request, "¡Pago exitoso! Gracias por tu compra.")
    registrar_evento(request, 'payment', notes={
        'event': 'payment_success',
        'pedido_id': pedido.id,
        'transaction_id': pedido.transaction_id or '',
    })

    return redirect('home')

@login_required
def cambiar_pago_paypal(request, pedido_id):
    """
    Cambia el método de pago de una reserva pendiente a PayPal
    y redirige al flujo de inicio de pago.
    """
    pedido = get_object_or_404(Pedido, id=pedido_id, usuario=request.user)

    if pedido.estado != EstadoPedido.PENDIENTE:
        messages.warning(request, "El pedido ya no está pendiente.")
        return redirect('mis_reservas')

    # Actualiza método
    pedido.metodo_pago = MetodoPago.ONLINE
    pedido.save(update_fields=['metodo_pago'])

    # Auditoría (opcional)
    registrar_evento(request, 'payment', notes={'event': 'switch_to_paypal', 'pedido_id': pedido.id})

    return redirect('iniciar_pago_paypal', pedido_id=pedido.id)





@login_required
def paypal_cancel(request):
    pedido_id = request.session.get('pedido_id')
    if pedido_id:
        pedido = get_object_or_404(Pedido, id=pedido_id, usuario=request.user)
        pedido.estado = EstadoPedido.CANCELADO
        pedido.estado_pago = EstadoPago.FALLIDO
        pedido.save()
        messages.warning(request, "El pago fue cancelado.")

        # Auditoría: pago cancelado
        registrar_evento(request, 'payment', notes={'event': 'payment_cancel', 'pedido_id': pedido.id})

    return redirect('ver_carrito')


# ---------------------------------------------------------------------------
# Mis pedidos / reservas
# ---------------------------------------------------------------------------

@login_required
def mis_reservas(request):
    reservas = Pedido.objects.filter(usuario=request.user, estado='pendiente').order_by('-fecha_pedido')
    # Auditoría (opcional)
    registrar_evento(request, 'other', notes={'event': 'reservations_list'})
    return render(request, 'app_tienda/mis_reservas.html', {'reservas': reservas})


@login_required
def mis_pedidos(request):
    pedidos = Pedido.objects.filter(usuario=request.user).exclude(estado='pendiente').order_by('-fecha_pedido')
    # Auditoría (opcional)
    registrar_evento(request, 'other', notes={'event': 'orders_list'})
    return render(request, 'app_tienda/mis_pedidos.html', {'pedidos': pedidos})


@login_required
@require_GET
def pedido_detalle_modal(request, pedido_id):
    """Devuelve en JSON el detalle del pedido del usuario autenticado."""
    pedido = get_object_or_404(Pedido, id=pedido_id, usuario=request.user)
    items_qs = PedidoItem.objects.filter(pedido=pedido).select_related("producto")

    items = []
    for it in items_qs:
        pu = float(it.precio_unitario)
        sub = pu * float(it.cantidad or 0)
        items.append({
            "producto": it.producto.nombre,
            "cantidad": int(it.cantidad or 0),
            "precio": f"{pu:.2f}",
            "subtotal": f"{sub:.2f}",
        })

    data = {
        "id": pedido.id,
        "fecha": timezone.localtime(pedido.fecha_pedido).strftime("%d/%m/%Y %H:%M"),
        "metodo_pago": pedido.metodo_pago or "-",
        "estado": pedido.estado,
        "estado_pago": pedido.estado_pago,
        "total": f"{float(pedido.total):.2f}",
        "items": items,
    }
    return JsonResponse({"ok": True, "pedido": data})


# ---------------------------------------------------------------------------
# Reportes y exportaciones (con auditoría)
# ---------------------------------------------------------------------------

@login_required
@staff_member_required
def reportes_admin(request):
    # Auditoría: acceso al panel de reportes con filtros
    registrar_evento(request, 'other', notes={'event': 'report_view', 'qs': request.GET.dict()})

    fecha_inicio_str = request.GET.get('fecha_inicio')
    fecha_fin_str    = request.GET.get('fecha_fin')
    metodo_pago      = request.GET.get('metodo_pago')

    # --- Normaliza rango de fechas ---
    hoy = now().date()
    fi = parse_date(fecha_inicio_str) if fecha_inicio_str else None
    ff = parse_date(fecha_fin_str)    if fecha_fin_str    else None

    if fi and not ff:
        ff = fi
    if ff and not fi:
        fi = ff

    # Fallback: últimos 7 días (incluyendo hoy)
    if not fi or not ff:
        ff = hoy
        fi = hoy - timedelta(days=6)

    if fi > ff:
        fi, ff = ff, fi  # intercambia si vienen invertidas

    # Limita a un rango razonable para gráficos (opcional, 90 días)
    max_days = 90
    if (ff - fi).days > max_days:
        fi = ff - timedelta(days=max_days)

    # --- Filtros base (exitosos / pendientes) + rango seleccionado ---
    filtro_exitosos = Q(estado_pago='exitoso') & Q(fecha_pedido__date__gte=fi) & Q(fecha_pedido__date__lte=ff)
    filtro_reservas = Q(estado_pago='pendiente') & Q(fecha_pedido__date__gte=fi) & Q(fecha_pedido__date__lte=ff)

    if metodo_pago:
        filtro_exitosos &= Q(metodo_pago=metodo_pago)
        filtro_reservas &= Q(metodo_pago=metodo_pago)

    # --- KPIs ---
    total_pedidos = Pedido.objects.filter(filtro_exitosos).count()
    total_ingresos = Pedido.objects.filter(filtro_exitosos).aggregate(total=Sum('total'))['total'] or 0
    reservas_pendientes = Pedido.objects.filter(filtro_reservas).count()

    # --- Serie "Pedidos por día" según el rango seleccionado ---
    def daterange(d1: date, d2: date):
        cur = d1
        while cur <= d2:
            yield cur
            cur = cur + timedelta(days=1)

    pedidos_por_dia = []
    for d in daterange(fi, ff):
        count = Pedido.objects.filter(filtro_exitosos & Q(fecha_pedido__date=d)).count()
        pedidos_por_dia.append({'fecha': d.strftime('%d/%m'), 'cantidad': int(count)})

    # --- Top productos (unidades) y métodos de pago (conteo) ya filtrados por rango ---
    productos_vendidos = list(
        PedidoItem.objects
        .filter(pedido__in=Pedido.objects.filter(filtro_exitosos))
        .values('producto__nombre')
        .annotate(total=Sum('cantidad'))
        .order_by('-total')[:5]
    )
    for p in productos_vendidos:
        p['total'] = int(p['total'] or 0)

    metodos_pago_data = list(
        Pedido.objects
        .filter(filtro_exitosos)
        .values('metodo_pago')
        .annotate(total=Count('id'))
    )
    for m in metodos_pago_data:
        m['total'] = int(m['total'] or 0)

    # --- JSON para el front ---
    reportes_json = json.dumps({
        'pedidosPorDia': pedidos_por_dia,
        'productosVendidos': productos_vendidos,
        'metodosPago': metodos_pago_data,
    })

    contexto = {
        'total_pedidos': total_pedidos,
        'total_ingresos': total_ingresos,
        'reservas_pendientes': reservas_pendientes,
        'reportes_json': reportes_json,
    }
    return render(request, 'app_tienda/reportes_admin.html', contexto)


def filtrar_pedidos(fecha_inicio: str | None, fecha_fin: str | None, metodo_pago: str | None):
    """
    Devuelve pedidos con pago exitoso, filtrados por fechas (inclusive) y método de pago.
    Usa los mismos criterios que el panel de reportes.
    """
    qs = Pedido.objects.filter(estado_pago='exitoso')  # <-- clave usada en los reportes

    if fecha_inicio:
        d = parse_date(fecha_inicio)
        if d:
            qs = qs.filter(fecha_pedido__date__gte=d)

    if fecha_fin:
        d = parse_date(fecha_fin)
        if d:
            qs = qs.filter(fecha_pedido__date__lte=d)

    if metodo_pago:  # '', None = todos
        qs = qs.filter(metodo_pago=metodo_pago)

    return qs.order_by('fecha_pedido')


def exportar_excel(request):
    fecha_inicio = request.GET.get('fecha_inicio')
    fecha_fin = request.GET.get('fecha_fin')
    metodo_pago = request.GET.get('metodo_pago')

    # Auditoría: exportación XLS
    registrar_evento(request, 'export', notes={'tipo': 'XLS', 'filters': request.GET.dict()})

    pedidos = filtrar_pedidos(fecha_inicio, fecha_fin, metodo_pago)

    output = io.BytesIO()
    workbook = xlsxwriter.Workbook(output)
    worksheet = workbook.add_worksheet('Pedidos')

    # Formatos
    fmt_header = workbook.add_format({'bold': True, 'bg_color': '#DDDDDD'})
    fmt_money = workbook.add_format({'num_format': '$#,##0.00'})
    fmt_right = workbook.add_format({'align': 'right'})

    # Encabezados
    headers = ['ID', 'Fecha', 'Método de Pago', 'Estado', 'Total']
    for col, header in enumerate(headers):
        worksheet.write(0, col, header, fmt_header)

    # Filas
    total_final = 0.0
    row = 1
    for pedido in pedidos:
        worksheet.write(row, 0, pedido.id)
        worksheet.write(row, 1, str(pedido.fecha_pedido.date()))
        worksheet.write(row, 2, pedido.metodo_pago or '-')
        worksheet.write(row, 3, pedido.estado_pago or '-')
        worksheet.write_number(row, 4, float(pedido.total or 0), fmt_money)
        total_final += float(pedido.total or 0)
        row += 1

    # Total general
    worksheet.write(row + 1, 3, "Total General", fmt_right)
    worksheet.write_number(row + 1, 4, total_final, fmt_money)

    # Ajustes de ancho (opcional)
    worksheet.set_column(0, 0, 8)
    worksheet.set_column(1, 1, 12)
    worksheet.set_column(2, 3, 18)
    worksheet.set_column(4, 4, 12)

    workbook.close()
    output.seek(0)

    filename = "reporte_pedidos.xlsx"
    response = HttpResponse(
        output.read(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def exportar_pdf(request):
    fecha_inicio = request.GET.get('fecha_inicio')
    fecha_fin = request.GET.get('fecha_fin')
    metodo_pago = request.GET.get('metodo_pago')

    # Auditoría: exportación PDF
    registrar_evento(request, 'export', notes={'tipo': 'PDF', 'filters': request.GET.dict()})

    pedidos = filtrar_pedidos(fecha_inicio, fecha_fin, metodo_pago)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    elements = []
    styles = getSampleStyleSheet()

    elements.append(Paragraph("Reporte de Pedidos", styles['Heading2']))
    elements.append(Spacer(1, 12))

    # Tabla
    data = [['ID', 'Fecha', 'Método de Pago', 'Estado', 'Total']]
    total_general = 0.0
    for pedido in pedidos:
        total = float(pedido.total or 0)
        data.append([
            pedido.id,
            str(pedido.fecha_pedido.date()),
            pedido.metodo_pago or '-',
            pedido.estado_pago or '-',
            f"${total:,.2f}"
        ])
        total_general += total

    data.append(['', '', '', 'Total General', f"${total_general:,.2f}"])

    table = Table(data, hAlign='LEFT', colWidths=[40, 80, 120, 90, 80])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
        ('FONTNAME',   (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('GRID',       (0, 0), (-1, -1), 0.5, colors.black),
        ('ALIGN',      (-1, 1), (-1, -1), 'RIGHT'),
        ('ALIGN',      (0, 0), (-1, 0), 'CENTER'),
    ]))

    elements.append(table)
    doc.build(elements)

    buffer.seek(0)
    return FileResponse(buffer, as_attachment=True, filename='reporte_pedidos.pdf')

# --- Helpers: mismo criterio de resumen que en admin ---
def _fmt_money(val):
    try:
        return f"${float(val):.2f}"
    except Exception:
        return str(val)

def _sumarizar_evento(action: str, notes: dict) -> str:
    """
    Devuelve un resumen legible para un registro de auditoría.
    Está alineado con el resumen que mostramos en el admin list.
    """
    notes = notes or {}
    ev = (notes.get("event") or "").strip()

    # Carrito
    if ev == "cart_add":
        prod = notes.get("producto_nombre") or f"ID {notes.get('producto_id')}"
        cant = notes.get("cantidad")
        return f"Añadió ‘{prod}’ al carrito (cantidad {cant})."
    if ev == "cart_update":
        # Si viene item_nombre úsalo, sino cae al ID
        prod = notes.get("item_nombre") or notes.get("producto_nombre") or f"item ID {notes.get('item_id')}"
        qty  = notes.get("cantidad")
        return f"Actualizó la cantidad de ‘{prod}’ a {qty}."
    if ev == "cart_remove":
        prod = notes.get("item_nombre") or notes.get("producto_nombre") or f"item ID {notes.get('removed_item_id')}"
        return f"Eliminó ‘{prod}’ del carrito."

    # Pedido creado (desde confirmar_pedido)
    if ev == "order_create":
        pid   = notes.get("pedido_id")
        metodo= notes.get("metodo") or "-"
        total = _fmt_money(notes.get("total"))
        return f"Creó el pedido #{pid} con método {metodo.capitalize()} por {total}."

    # PayPal
    if ev == "paypal_order_created":
        pid   = notes.get("pedido_id")
        total = _fmt_money(notes.get("amount"))
        return f"Inició pago en PayPal para el pedido #{pid} ({total})."
    if ev == "payment_success":
        pid = notes.get("pedido_id")
        return f"Completó exitosamente el pago del pedido #{pid}."
    if ev == "payment_cancel":
        pid = notes.get("pedido_id")
        return f"Canceló el flujo de pago de PayPal (pedido #{pid})."

    # Listados
    if ev == "reservations_list":
        return "Consultó la pantalla de ‘Mis reservas’."
    if ev == "orders_list":
        return "Consultó la pantalla de ‘Mis pedidos’."
    if ev == "report_view":
        return "Abrió el panel de reportes (con filtros)."
    if action == "export":
        t = (notes.get("tipo") or "").upper()
        return f"Exportó los pedidos a {t}."

    # Señales de modelo (create/update/delete) con difs útiles
    model = notes.get("model")
    if model == "Pedido":
        oid = notes.get("object_id")
        if action == "create":
            after = notes.get("after") or {}
            total = _fmt_money(after.get("total"))
            met   = (after.get("metodo_pago") or "-")
            return f"Se creó Pedido #{oid} (método: {met}, total: {total})."
        if action == "update":
            before = notes.get("before") or {}
            after  = notes.get("after")  or {}
            cambios = []
            if "estado" in before or "estado" in after:
                be = before.get("estado"); af = after.get("estado")
                if be != af:
                    cambios.append(f"estado {be} → {af}")
            if "estado_pago" in before or "estado_pago" in after:
                be = before.get("estado_pago"); af = after.get("estado_pago")
                if be != af:
                    cambios.append(f"pago {be} → {af}")
            if cambios:
                return f"Actualizó Pedido #{oid}: " + ", ".join(cambios) + "."
            return f"Actualizó Pedido #{oid}."
        if action == "delete":
            return f"Se eliminó Pedido #{oid}."

    # Login/Logout
    if action == "login":
        return "Inició sesión (login)."
    if ev == "logout":
        return "Cerró sesión (logout)."

    # Fallback genérico
    return f"Acción registrada: {action}"

@login_required
def timeline_pedido(request, pedido_id: int):
    """
    Historial 'amigable' del pedido: muestra un resumen legible
    y deja el JSON técnico en un <details>.
    Incluye tanto notas con 'pedido_id' como registros de señales (model/object_id).
    """
    # Registros asociados por distintas vías
    logs = (AuditLog.objects
            .filter(
                Q(notes__pedido_id=pedido_id) |
                Q(notes__object_id=str(pedido_id)) |
                Q(notes__after__id=pedido_id) |
                Q(notes__before__id=pedido_id)
            )
            .select_related("user")
            .order_by("-created_at"))

    filas = []
    for ev in logs:
        try:
            resumen = _sumarizar_evento(ev.action, ev.notes or {})
        except Exception:
            resumen = f"Acción registrada: {ev.action}"
        filas.append({
            "created_at": ev.created_at,
            "user_email": getattr(ev.user, "email", "—"),
            "action": ev.action,
            "method": ev.method or "—",
            "path": ev.path or "—",
            "ip": ev.ip_address or "—",
            "summary": resumen,
            "notes_json": json.dumps(ev.notes, ensure_ascii=False, indent=2) if ev.notes else "",
        })

    # Si no hay nada, mostramos una sola fila neutral
    if not filas:
        filas = [{
            "created_at": None,
            "user_email": "—",
            "action": "—",
            "method": "—",
            "path": "—",
            "ip": "—",
            "summary": "Aún no hay eventos de auditoría para este pedido.",
            "notes_json": "",
        }]

    return render(request, "app_tienda/timeline_pedido.html", {
        "pedido_id": pedido_id,
        "filas": filas,
    })

# ---------------------------------------------------------------------------
# Alertas Admin: Polling y marcar atendida
# ---------------------------------------------------------------------------

@login_required
@staff_member_required
@never_cache
def alertas_admin_poll(request):
    """
    Devuelve el conteo de no atendidas y un resumen de las últimas (no atendidas).
    """
    limite = int(request.GET.get('limit', '8') or 8)
    qs = (AlertaAdmin.objects
          .filter(atendido=False)
          .select_related('pedido', 'usuario')
          .order_by('-creado_en')[:limite])

    data = []
    for a in qs:
        # URL al cambio del Pedido en Admin
        try:
            url_admin_pedido = reverse("admin:app_tienda_pedido_change", args=[a.pedido_id])
        except Exception:
            url_admin_pedido = ""
        # URL a timeline existente
        try:
            url_timeline = reverse("timeline_pedido", args=[a.pedido_id])
        except Exception:
            url_timeline = ""

        data.append({
            "id": a.id,
            "evento": a.evento,
            "resumen": a.resumen,
            "pedido_id": a.pedido_id,
            "creado_en": timezone.localtime(a.creado_en).strftime("%d/%m %H:%M"),
            "url_admin_pedido": url_admin_pedido,
            "url_timeline": url_timeline,
        })

    return JsonResponse({
        "ok": True,
        "count": int(AlertaAdmin.objects.filter(atendido=False).count()),
        "items": data
    })


@login_required
@staff_member_required
@require_POST
@csrf_exempt  # si lo prefieres con CSRF, quita esta línea y envía X-CSRFToken desde JS
def alertas_admin_marcar_atendida(request):
    """
    Marca una alerta como atendida (POST: id).
    """
    try:
        payload = json.loads(request.body.decode('utf-8')) if request.body else request.POST
        alerta_id = int(payload.get("id"))
        a = AlertaAdmin.objects.get(pk=alerta_id)
        a.atendido = True
        a.save(update_fields=['atendido'])
        return JsonResponse({"ok": True})
    except Exception as e:
        return JsonResponse({"ok": False, "error": str(e)}, status=400)
