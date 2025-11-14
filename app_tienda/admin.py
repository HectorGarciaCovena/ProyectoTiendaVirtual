from django.contrib import admin, messages
from django.utils.html import format_html
from django.urls import reverse
from django import forms
from django.http import HttpResponse
import csv
from django.utils.safestring import mark_safe

from .models import (
    Producto, Categoria, Pedido, DetallePedido, Usuario, Reserva,
    Pago, ChatbotFAQ, Notificacion, Slider, ProcesoElaboracion, PedidoReserva,
    EstadoPedido, EstadoPago, MetodoPago, AuditLog, AlertaAdmin
)

# ================================================================
# PRODUCTO / CATEGORIA
# ================================================================

class BooleanSelect(forms.Select):
    def __init__(self, attrs=None):
        super().__init__(attrs, choices=((True, "Sí"), (False, "No")))

class ProductoAdminForm(forms.ModelForm):
    stock_habilitado = forms.TypedChoiceField(
        label="Stock disponible",
        choices=((True, "Sí"), (False, "No")),
        coerce=lambda x: x in (True, "True", "true", "1"),
        widget=BooleanSelect
    )
    class Meta:
        model = Producto
        fields = "__all__"

@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    form = ProductoAdminForm

    def get_changelist_form(self, request, **kwargs):
        return ProductoAdminForm

    list_display = ['nombre', 'precio_unitario', 'stock_habilitado', 'es_activo', 'imagen_preview']
    list_editable = ['stock_habilitado', 'es_activo']
    readonly_fields = ['imagen_preview']
    search_fields = ['nombre', 'descripcion']
    list_filter = ['es_activo', 'stock_habilitado', 'categoria']

    def imagen_preview(self, obj):
        if obj.imagen:
            return format_html(
                '<img src="{}" width="60" height="60" style="object-fit: cover;" />',
                obj.imagen.url
            )
        return "(Sin imagen)"
    imagen_preview.short_description = "Imagen"

@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'es_visible', 'orden']
    list_editable = ['orden']
    ordering = ['orden']
    search_fields = ['nombre']

# ================================================================
# ACCIONES PARA PEDIDOS (compartidas)
# ================================================================

def marcar_como_pagado(modeladmin, request, queryset):
    actualizados = 0
    for pedido in queryset:
        if pedido.estado != EstadoPedido.PAGADO or pedido.estado_pago != EstadoPago.EXITOSO:
            pedido.estado = EstadoPedido.PAGADO
            pedido.estado_pago = EstadoPago.EXITOSO
            pedido.save()
            actualizados += 1
    if actualizados:
        messages.success(request, f"{actualizados} pedido(s) marcados como PAGADO/EXITOSO.")
    else:
        messages.warning(request, "No hubo cambios (ya estaban pagados).")
marcar_como_pagado.short_description = "Marcar como PAGADO (y pago EXITOSO)"

def marcar_pago_exitoso(modeladmin, request, queryset):
    actualizados = 0
    for pedido in queryset:
        if pedido.estado_pago != EstadoPago.EXITOSO:
            pedido.estado_pago = EstadoPago.EXITOSO
            pedido.save()
            actualizados += 1
    if actualizados:
        messages.success(request, f"{actualizados} pedido(s) con pago EXITOSO.")
    else:
        messages.warning(request, "No hubo cambios (ya estaban con pago exitoso).")
marcar_pago_exitoso.short_description = "Marcar PAGO como EXITOSO (sin tocar estado)"

def cancelar_pedido(modeladmin, request, queryset):
    actualizados = 0
    for pedido in queryset:
        nuevo_estado_pago = pedido.estado_pago
        if pedido.estado_pago == EstadoPago.EXITOSO:
            nuevo_estado_pago = EstadoPago.REEMBOLSADO
        elif pedido.estado_pago in (EstadoPago.PENDIENTE, EstadoPago.FALLIDO):
            nuevo_estado_pago = EstadoPago.FALLIDO

        if pedido.estado != EstadoPedido.CANCELADO or pedido.estado_pago != nuevo_estado_pago:
            pedido.estado = EstadoPedido.CANCELADO
            pedido.estado_pago = nuevo_estado_pago
            pedido.save()
            actualizados += 1
    if actualizados:
        messages.success(request, f"{actualizados} pedido(s) cancelados.")
    else:
        messages.warning(request, "No hubo cambios (ya estaban cancelados).")
cancelar_pedido.short_description = "Cancelar pedido (reembolsa si ya estaba pagado)"

def reembolsar_pago(modeladmin, request, queryset):
    actualizados = 0
    for pedido in queryset:
        if pedido.estado_pago != EstadoPago.REEMBOLSADO:
            pedido.estado_pago = EstadoPago.REEMBOLSADO
            pedido.save()
            actualizados += 1
    if actualizados:
        messages.success(request, f"{actualizados} pedido(s) con pago reembolsado.")
    else:
        messages.warning(request, "No hubo cambios (ya estaban reembolsados).")
reembolsar_pago.short_description = "Marcar pago como REEMBOLSADO"

# ================================================================
# PEDIDO
# ================================================================

@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = [
        'id', 'usuario', 'telefono_cliente', 'estado', 'metodo_pago', 'estado_pago',
        'total', 'transaction_id', 'fecha_pedido', 'historial_link'
    ]
    list_editable = ['estado', 'estado_pago']
    list_filter = ['estado', 'estado_pago', 'metodo_pago', 'fecha_pedido']
    search_fields = ['id', 'usuario__email', 'usuario__nombre_completo', 'transaction_id']
    date_hierarchy = 'fecha_pedido'

    actions = (
        "conciliar_pedidos",          # ← Sólo aquí
        "marcar_como_pagado",
        "marcar_pago_exitoso",
        "cancelar_pedido",
        "reembolsar_pago",
    )
    actions_on_top = True
    actions_on_bottom = True

    readonly_fields = ['datos_cliente', 'contacto_rapido', 'fecha_pedido']

    fieldsets = (
        (None, {
            'fields': (
                'usuario', 'estado', 'estado_pago', 'metodo_pago', 'total',
                'transaction_id', 'fecha_pedido',
            )
        }),
        ('Contacto del cliente', {
            'classes': ('collapse',),
            'fields': ('datos_cliente', 'contacto_rapido'),
        }),
    )

    # -------- Acción local: Conciliar con PayPal (SOLO en Pedidos)
    @admin.action(permissions=['change'], description="Conciliar pagos con PayPal")
    def conciliar_pedidos(self, request, queryset):
        # Protección extra por si se invoca desde otro modelo (no debería).
        if queryset.model is not Pedido:
            self.message_user(request, "Acción disponible solo para Pedidos.", level=messages.WARNING)
            return

        qs = queryset.filter(
            metodo_pago=MetodoPago.ONLINE,
            transaction_id__isnull=False
        ).exclude(transaction_id="")

        total = queryset.count()
        candidatos = qs.count()
        actualizados = 0
        sin_cambios = 0
        omitidos = total - candidatos
        errores = 0

        for pedido in qs.iterator():
            previo = pedido.estado_pago
            try:
                _ = pedido.conciliar_pago()  # método del modelo
                if pedido.estado_pago != previo:
                    actualizados += 1
                else:
                    sin_cambios += 1
            except Exception as exc:
                errores += 1
                self.message_user(
                    request,
                    f"Pedido #{pedido.id}: error al conciliar ({exc}).",
                    level=messages.WARNING,
                )

        if actualizados:
            self.message_user(
                request,
                f"Conciliación completada: {actualizados} actualizado(s), {sin_cambios} sin cambios, "
                f"{omitidos} omitido(s), {errores} con error.",
                level=messages.SUCCESS,
            )
        else:
            self.message_user(
                request,
                f"Conciliación finalizada: {sin_cambios} sin cambios, {omitidos} omitido(s), {errores} con error.",
                level=messages.INFO,
            )

    # -------- Helpers columnas / campos calculados
    def historial_link(self, obj):
        url = reverse("timeline_pedido", args=[obj.pk])
        return format_html(
            '<a class="button" href="{}" target="_blank" '
            'style="padding:3px 8px;border:1px solid #999;border-radius:4px;">Historial</a>',
            url
        )
    historial_link.short_description = "Auditoría"

    def telefono_cliente(self, obj):
        return getattr(obj.usuario, 'telefono', '') or '—'
    telefono_cliente.short_description = "Teléfono"

    def datos_cliente(self, obj):
        u = obj.usuario
        nombre = getattr(u, 'nombre_completo', '') or '—'
        email  = getattr(u, 'email', '') or '—'
        tel    = getattr(u, 'telefono', '') or '—'
        html = f"""
        <div style="line-height:1.55">
          <div><strong>Nombre:</strong> {nombre}</div>
          <div><strong>Email:</strong> {email}</div>
          <div><strong>Teléfono:</strong> {tel}</div>
        </div>
        """
        return mark_safe(html)
    datos_cliente.short_description = "Datos del cliente"

    def contacto_rapido(self, obj):
        u = obj.usuario
        nombre = getattr(u, 'nombre_completo', '') or ''
        email  = getattr(u, 'email', '') or ''
        tel    = ''.join(ch for ch in (getattr(u, 'telefono', '') or '') if ch.isdigit())

        from django.utils.http import urlencode
        msj_wa = f"Hola {nombre}, te contactamos de Garcia's sobre tu pedido #{obj.id}."
        wa_qs  = urlencode({'text': msj_wa})
        wa_url = f"https://wa.me/{tel}?{wa_qs}" if tel else ""
        mail_qs = urlencode({'subject': f"Pedido #{obj.id} – Garcia's",
                             'body': f"Hola {nombre},\n\nSobre tu pedido #{obj.id} ..."})
        mailto = f"mailto:{email}?{mail_qs}" if email else ""
        telurl = f"tel:{tel}" if tel else ""

        parts = []
        if wa_url:
            parts.append('<a class="button" target="_blank" href="{}" style="display:inline-block;margin-right:6px;padding:6px 10px;background:#25D366;color:#fff;border-radius:6px;text-decoration:none;">WhatsApp</a>'.format(wa_url))
        if telurl:
            parts.append('<a class="button" href="{}" style="display:inline-block;margin-right:6px;padding:6px 10px;background:#0d6efd;color:#fff;border-radius:6px;text-decoration:none;">Llamar</a>'.format(telurl))
        if mailto:
            parts.append('<a class="button" href="{}" style="display:inline-block;padding:6px 10px;background:#6c757d;color:#fff;border-radius:6px;text-decoration:none;">Email</a>'.format(mailto))

        if not parts:
            return mark_safe('<span class="text-muted">Sin datos de contacto</span>')
        return mark_safe(' '.join(parts))
    contacto_rapido.short_description = "Acciones rápidas"

    def save_model(self, request, obj, form, change):
        """
        Regla:
        - Si el admin CAMBIÓ 'estado_pago' manualmente, respetar su elección.
        - Si NO lo cambió y sí cambió 'estado', aplicar las reglas automáticas.
        """
        if change:
            cambio_estado = 'estado' in form.changed_data
            cambio_estado_pago = 'estado_pago' in form.changed_data

            if cambio_estado and not cambio_estado_pago:
                # Auto-ajuste SOLO cuando no se tocó estado_pago
                if obj.estado in (
                    EstadoPedido.PAGADO,
                    EstadoPedido.EN_PREPARACION,
                    EstadoPedido.EN_RUTA,
                    EstadoPedido.ENTREGADO,
                ):
                    obj.estado_pago = EstadoPago.EXITOSO

                elif obj.estado == EstadoPedido.CANCELADO:
                    try:
                        previo = type(obj).objects.only('estado_pago').get(pk=obj.pk).estado_pago
                    except type(obj).DoesNotExist:
                        previo = None
                    obj.estado_pago = (
                        EstadoPago.REEMBOLSADO if previo == EstadoPago.EXITOSO else EstadoPago.FALLIDO
                    )

        super().save_model(request, obj, form, change)

# ================================================================
# PEDIDO RESERVA (proxy: solo pendientes)
# ================================================================

@admin.register(PedidoReserva)
class PedidoReservaAdmin(admin.ModelAdmin):
    list_display = ['id', 'usuario', 'metodo_pago', 'estado', 'estado_pago', 'total', 'fecha_pedido']
    list_editable = ['estado']
    list_filter = ['metodo_pago', 'estado_pago', 'fecha_pedido']
    search_fields = ['id', 'usuario__email', 'usuario__nombre_completo']
    date_hierarchy = 'fecha_pedido'
    actions = [marcar_como_pagado, marcar_pago_exitoso, cancelar_pedido, reembolsar_pago]  # ← sin conciliar

    def get_queryset(self, request):
        return super().get_queryset(request).filter(estado=EstadoPedido.PENDIENTE)

    def save_model(self, request, obj, form, change):
        if change:
            cambio_estado = 'estado' in form.changed_data
            cambio_estado_pago = 'estado_pago' in form.changed_data

            if cambio_estado and not cambio_estado_pago:
                if obj.estado in (
                    EstadoPedido.PAGADO,
                    EstadoPedido.EN_PREPARACION,
                    EstadoPedido.EN_RUTA,
                    EstadoPedido.ENTREGADO,
                ):
                    obj.estado_pago = EstadoPago.EXITOSO

                elif obj.estado == EstadoPedido.CANCELADO:
                    try:
                        previo = type(obj).objects.only('estado_pago').get(pk=obj.pk).estado_pago
                    except type(obj).DoesNotExist:
                        previo = None
                    obj.estado_pago = (
                        EstadoPago.REEMBOLSADO if previo == EstadoPago.EXITOSO else EstadoPago.FALLIDO
                    )

        super().save_model(request, obj, form, change)

# ================================================================
# DETALLE / USUARIO / RESERVA / PAGO / FAQ / NOTIF / SLIDER / PROCESO
# ================================================================

@admin.register(DetallePedido)
class DetallePedidoAdmin(admin.ModelAdmin):
    list_display = ['pedido', 'producto', 'cantidad', 'precio_unitario']
    search_fields = ['pedido__id', 'producto__nombre']

@admin.register(Usuario)
class UsuarioAdmin(admin.ModelAdmin):
    list_display = ['email', 'nombre_completo', 'telefono', 'rol', 'esta_activo', 'fecha_registro']
    search_fields = ['email', 'nombre_completo']
    list_filter = ['rol', 'esta_activo']
    date_hierarchy = 'fecha_registro'

@admin.register(Reserva)
class ReservaAdmin(admin.ModelAdmin):
    list_display = ['usuario', 'fecha_evento', 'cantidad_personas', 'pedido']
    search_fields = ['usuario__email', 'usuario__nombre_completo']
    list_filter = ['fecha_evento']

@admin.register(Pago)
class PagoAdmin(admin.ModelAdmin):
    list_display = ['id', 'pedido', 'metodo', 'monto', 'estado', 'fecha_pago']
    list_filter = ['metodo', 'estado', 'fecha_pago']
    search_fields = ['id', 'pedido__id', 'pedido__usuario__email']
    date_hierarchy = 'fecha_pago'

@admin.register(ChatbotFAQ)
class ChatbotFAQAdmin(admin.ModelAdmin):
    list_display = ['pregunta']
    search_fields = ['pregunta', 'palabras_clave']

@admin.register(Notificacion)
class NotificacionAdmin(admin.ModelAdmin):
    list_display = ['usuario', 'pedido', 'asunto', 'enviado', 'fecha_creacion']
    list_filter = ['enviado', 'fecha_creacion']
    search_fields = ['usuario__email', 'asunto']
    date_hierarchy = 'fecha_creacion'

@admin.register(Slider)
class SliderAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'orden', 'es_visible']
    list_editable = ['orden', 'es_visible']
    search_fields = ['titulo']
    list_filter = ['es_visible']

@admin.register(ProcesoElaboracion)
class ProcesoElaboracionAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'fecha_creacion')
    search_fields = ('titulo',)
    date_hierarchy = 'fecha_creacion'

# ================================================================
# AUDITORÍA
# ================================================================

@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display   = ("created_at", "user_email", "action", "descripcion_evento", "ip_address")
    list_filter    = ("action", "created_at", "method")
    search_fields  = ("user__email", "path", "user_agent", "notes")
    date_hierarchy = "created_at"
    ordering       = ("-created_at",)

    readonly_fields = ("created_at", "user", "session_key", "ip_address",
                       "user_agent", "action", "notes", "path", "method")

    actions = ["exportar_csv"]

    def user_email(self, obj):
        return getattr(obj.user, "email", "—")
    user_email.short_description = "Usuario"

    def short_notes(self, obj):
        txt = str(obj.notes) if obj.notes else ""
        return (txt[:100] + "…") if len(txt) > 100 else txt
    short_notes.short_description = "Notas"

    def _nombre_producto(self, producto_id):
        if not producto_id:
            return None
        cache = getattr(self, "_prod_cache", {})
        if producto_id in cache:
            return cache[producto_id]
        try:
            from .models import Producto
            nombre = Producto.objects.only("nombre").get(pk=producto_id).nombre
        except Exception:
            nombre = None
        cache[producto_id] = nombre
        setattr(self, "_prod_cache", cache)
        return nombre

    def descripcion_evento(self, obj):
        n = obj.notes or {}
        e = str(n.get('event', '')).lower()

        def _f(v, default=0.0):
            try:
                return float(v if v not in (None, '') else default)
            except Exception:
                return default

        if e == 'login':
            return "Inició sesión en el sistema."
        if e == 'logout':
            return "Cerró sesión."
        if e == 'cart_add':
            nombre = n.get('producto') or self._nombre_producto(n.get('producto_id'))
            etiqueta = f"‘{nombre}’" if nombre else f"producto ID {n.get('producto_id')}"
            return f"Añadió {etiqueta} al carrito (cantidad {n.get('cantidad')})."
        if e == 'cart_update':
            nombre = n.get('producto')
            if not nombre:
                try:
                    from .models import CarritoItem
                    ci = CarritoItem.objects.select_related("producto").only("producto__nombre").get(pk=n.get('item_id'))
                    nombre = ci.producto.nombre
                except Exception:
                    nombre = None
            etiqueta = f"‘{nombre}’" if nombre else f"item ID {n.get('item_id')}"
            return f"Actualizó la cantidad de {etiqueta} a {n.get('cantidad')}."
        if e == 'cart_remove':
            nombre = n.get('producto')
            if nombre:
                return f"Eliminó ‘{nombre}’ del carrito."
            return f"Eliminó el item ID {n.get('removed_item_id')} del carrito."

        if e == 'order_create':
            metodo = (n.get('metodo') or '').replace('_', ' ').title()
            return f"Creó el pedido #{n.get('pedido_id')} con método {metodo} por ${_f(n.get('total')):.2f}."
        if e == 'paypal_order_created':
            return f"Inició pago en PayPal para el pedido #{n.get('pedido_id')} (${_f(n.get('amount')):.2f})."
        if e == 'payment_success':
            return f"Completó exitosamente el pago del pedido #{n.get('pedido_id')}."
        if e == 'payment_cancel':
            return f"Canceló el pago del pedido #{n.get('pedido_id')}."
        if e == 'reservation_cancel':
            return f"Canceló la reserva/pedido #{n.get('pedido_id')}."
        if e == 'report_view':
            return "Consultó el panel de reportes administrativos."
        if e == 'export':
            tipo = str(n.get('tipo', '')).upper()
            return f"Exportó un reporte en formato {tipo}."
        if e == 'profile_update':
            return "Actualizó los datos de su perfil."
        if e == 'register':
            return "Registró una nueva cuenta de usuario."

        return f"Acción registrada: {obj.action}"
    descripcion_evento.short_description = "Resumen del evento"

    def has_add_permission(self, request):
        return False

    def exportar_csv(self, request, queryset):
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = 'attachment; filename="audit_log.csv"'
        writer = csv.writer(resp)
        writer.writerow([
            "created_at", "user", "action", "method", "path", "ip_address",
            "notes", "user_agent", "session_key"
        ])
        for r in queryset.iterator():
            writer.writerow([
                r.created_at.isoformat(timespec="seconds"),
                getattr(r.user, "email", ""),
                r.action,
                r.method,
                r.path,
                r.ip_address or "",
                r.notes,
                (r.user_agent or "")[:200],
                r.session_key or "",
            ])
        return resp
    exportar_csv.short_description = "Exportar selección a CSV"

# ================================================================
# ALERTAS ADMIN
# ================================================================

def _wa_link(telefono: str, mensaje: str):
    if not telefono:
        return ""
    from django.utils.http import urlencode
    q = urlencode({'text': mensaje})
    tel = ''.join(ch for ch in telefono if ch.isdigit())
    return f"https://wa.me/{tel}?{q}"

def _mailto_link(email: str, asunto: str, cuerpo: str):
    if not email:
        return ""
    from django.utils.http import urlencode
    qs = urlencode({'subject': asunto, 'body': cuerpo})
    return f"mailto:{email}?{qs}"

@admin.register(AlertaAdmin)
class AlertaAdminAdmin(admin.ModelAdmin):
    list_display  = ('creado_en','evento','pedido_link','cliente','total_fmt','contactos','atendido')
    list_filter   = ('evento','atendido','creado_en')
    search_fields = ('pedido__id','usuario__email','usuario__nombre_completo','resumen','detalle')
    actions       = ('marcar_atendido','marcar_no_atendido')
    date_hierarchy = 'creado_en'
    ordering      = ('-creado_en',)

    def total_fmt(self, obj):
        try:
            return f"${float(obj.total):.2f}"
        except Exception:
            return "-"

    def cliente(self, obj):
        nombre = obj.nombre_cli or '—'
        tel    = obj.telefono or '—'
        return f"{nombre} · {tel}"
    cliente.short_description = "Cliente"

    def pedido_link(self, obj):
        url = reverse("admin:app_tienda_pedido_change", args=[obj.pedido_id])
        return format_html('<a href="{}">#{}</a>', url, obj.pedido_id)
    pedido_link.short_description = "Pedido"

    def contactos(self, obj):
        msj_wa = f"Hola {obj.nombre_cli or ''}, te contactamos de Garcia's sobre tu pedido #{obj.pedido_id}."
        wa  = _wa_link(obj.telefono, msj_wa) if obj.telefono else ""
        ml  = _mailto_link(obj.email, f"Pedido #{obj.pedido_id} – Garcia's",
                           f"Hola {obj.nombre_cli or ''},\n\nSobre tu pedido #{obj.pedido_id} ...") if obj.email else ""
        tel = f"tel:{''.join(ch for ch in (obj.telefono or '') if ch.isdigit())}" if obj.telefono else ""

        parts = []
        if wa:  parts.append(f'<a class="button" target="_blank" href="{wa}">WhatsApp</a>')
        if tel: parts.append(f'<a class="button" href="{tel}">Llamar</a>')
        if ml:  parts.append(f'<a class="button" href="{ml}">Email</a>')
        return mark_safe(' '.join(parts) if parts else '<span class="text-muted">—</span>')
    contactos.short_description = "Contactar"

    @admin.action(description="Marcar como atendida")
    def marcar_atendido(self, request, queryset):
        n = queryset.update(atendido=True)
        self.message_user(request, f"{n} alerta(s) marcadas como atendidas.", level=messages.SUCCESS)

    @admin.action(description="Marcar como NO atendida")
    def marcar_no_atendido(self, request, queryset):
        n = queryset.update(atendido=False)
        self.message_user(request, f"{n} alerta(s) marcadas como no atendidas.", level=messages.INFO)
