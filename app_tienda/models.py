import uuid
import requests
from decimal import Decimal
from datetime import datetime, date
from PIL import Image

from django.db import models, transaction
from django.utils import timezone
from django.utils.timezone import make_naive, is_aware, get_current_timezone
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
from django.conf import settings


# ================================================================
# ENUMS
# ================================================================

class EstadoPedido(models.TextChoices):
    PENDIENTE      = 'pendiente', 'Pendiente'
    PAGADO         = 'pagado', 'Pagado'
    EN_PREPARACION = 'en_preparacion', 'En preparación'
    EN_RUTA        = 'en_ruta', 'En ruta'
    ENTREGADO      = 'entregado', 'Entregado'
    CANCELADO      = 'cancelado', 'Cancelado'


class MetodoPago(models.TextChoices):
    ONLINE         = 'online', 'PayPal'
    TARJETA        = 'tarjeta', 'Tarjeta'
    TRANSFERENCIA  = 'transferencia', 'Transferencia Bancaria'
    CONTRA_ENTREGA = 'contra_entrega', 'Contra Entrega'


class EstadoPago(models.TextChoices):
    PENDIENTE   = 'pendiente', 'Pendiente'
    EXITOSO     = 'exitoso', 'Exitoso'
    FALLIDO     = 'fallido', 'Fallido'
    REEMBOLSADO = 'reembolsado', 'Reembolsado'


class RolUsuario(models.TextChoices):
    CLIENTE = 'cliente', 'Cliente'
    ADMIN   = 'admin', 'Administrador'


# ================================================================
# USUARIO PERSONALIZADO
# ================================================================

class UsuarioManager(BaseUserManager):
    def create_user(self, email, nombre_completo, password=None, **extra_fields):
        if not email:
            raise ValueError("El email es obligatorio")
        email = self.normalize_email(email)
        user = self.model(email=email, nombre_completo=nombre_completo, **extra_fields)
        user.set_password(password)
        user.save()
        return user

    def create_superuser(self, email, nombre_completo, password=None, **extra_fields):
        extra_fields.setdefault('rol', RolUsuario.ADMIN)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_staff', True)
        return self.create_user(email, nombre_completo, password, **extra_fields)


class Usuario(AbstractBaseUser, PermissionsMixin):
    nombre_completo    = models.CharField(max_length=150)
    email              = models.EmailField(unique=True)
    telefono           = models.CharField(max_length=20, blank=True)
    direccion          = models.TextField(blank=True, null=True)
    fecha_registro     = models.DateTimeField(auto_now_add=True)
    esta_activo        = models.BooleanField(default=True)
    rol                = models.CharField(max_length=20, choices=RolUsuario.choices, default=RolUsuario.CLIENTE)
    foto_perfil        = models.ImageField(upload_to='fotos_perfil/', blank=True, null=True)
    accepted_terms_at  = models.DateTimeField(null=True, blank=True)

    is_staff = models.BooleanField(default=False)
    objects  = UsuarioManager()

    USERNAME_FIELD  = 'email'
    REQUIRED_FIELDS = ['nombre_completo']

    def __str__(self):
        return self.email

    def get_foto(self):
        if self.foto_perfil:
            return self.foto_perfil.url
        return '/static/img/default_profile.png'

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.foto_perfil:
            ruta_imagen = self.foto_perfil.path
            try:
                with Image.open(ruta_imagen) as img:
                    max_size = (400, 400)
                    if img.height > 400 or img.width > 400:
                        img.thumbnail(max_size)
                        img.save(ruta_imagen)
            except Exception as e:
                print(f"[ERROR] No se pudo redimensionar la imagen: {e}")


# ================================================================
# MODELOS DE TIENDA
# ================================================================

class Categoria(models.Model):
    nombre       = models.CharField(max_length=60)
    descripcion  = models.TextField(blank=True)
    es_visible   = models.BooleanField(default=True)
    imagen       = models.ImageField(upload_to='categorias/', blank=True, null=True)
    orden        = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['orden']

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    categoria          = models.ForeignKey(Categoria, on_delete=models.SET_NULL, null=True)
    nombre             = models.CharField(max_length=150)
    descripcion        = models.TextField(blank=True)
    imagen             = models.ImageField(upload_to='productos/', blank=True, null=True)
    precio_unitario    = models.DecimalField(max_digits=10, decimal_places=2)
    stock_habilitado   = models.BooleanField(default=True, verbose_name="Stock disponible (Sí/No)")
    es_activo          = models.BooleanField(default=True)
    fecha_creacion     = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion= models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.nombre

    @property
    def disponible_para_venta(self) -> bool:
        return self.es_activo and self.stock_habilitado


# ================================================================
# HELPERS
# ================================================================

def _limpiar_carrito_usuario(usuario):
    """Elimina los items del carrito en BD para el usuario dado."""
    try:
        carrito = Carrito.objects.filter(usuario=usuario).first()
        if carrito:
            CarritoItem.objects.filter(carrito=carrito).delete()
    except Exception as e:
        print(f"[WARN] No se pudo limpiar el carrito del usuario {usuario.id if usuario else 'N/A'}: {e}")


# ================================================================
# INTEGRACIÓN PAYPAL (helpers simples)
# ================================================================

def get_paypal_access_token():
    """
    Obtiene el token de acceso de PayPal.
    Requiere PAYPAL_CLIENT_ID y PAYPAL_CLIENT_SECRET en settings.
    """
    cid  = getattr(settings, "PAYPAL_CLIENT_ID", "")
    csec = getattr(settings, "PAYPAL_CLIENT_SECRET", "")
    base = getattr(settings, "PAYPAL_API_BASE", "https://api-m.sandbox.paypal.com")

    if not cid or not csec:
        raise ValueError("Credenciales de PayPal no configuradas.")

    resp = requests.post(
        f"{base}/v1/oauth2/token",
        auth=(cid, csec),
        data={"grant_type": "client_credentials"},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json().get("access_token")


def paypal_get_order(order_id, access_token):
    base = getattr(settings, "PAYPAL_API_BASE", "https://api-m.sandbox.paypal.com")
    resp = requests.get(
        f"{base}/v2/checkout/orders/{order_id}",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


# ================================================================
# PEDIDO Y RELACIONADOS
# ================================================================

class Pedido(models.Model):
    usuario = models.ForeignKey('Usuario', on_delete=models.CASCADE)

    estado = models.CharField(
        max_length=20,
        choices=EstadoPedido.choices,
        default=EstadoPedido.PENDIENTE
    )

    metodo_pago = models.CharField(
        max_length=20,
        choices=MetodoPago.choices,
        null=False,
        blank=False
    )

    estado_pago = models.CharField(
        max_length=20,
        choices=EstadoPago.choices,
        default=EstadoPago.PENDIENTE
    )

    total            = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    fecha_pedido     = models.DateTimeField(auto_now_add=True)
    fecha_reserva    = models.DateField(blank=True, null=True)
    direccion_entrega= models.TextField(blank=True, null=True)
    notas_cliente    = models.TextField(blank=True, null=True)

    # ID de la orden/transaction de PayPal (para conciliación)
    transaction_id = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        db_index=True,
        verbose_name="ID de Transacción (PayPal)"
    )

    # 🆕 Sello de última conciliación
    last_reconciled_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Pedido #{self.id}"

    def save(self, *args, **kwargs):
        estado_anterior = None
        estado_pago_anterior = None

        if self.pk:
            previo = Pedido.objects.only('estado', 'estado_pago').get(pk=self.pk)
            estado_anterior = previo.estado
            estado_pago_anterior = previo.estado_pago

        super().save(*args, **kwargs)

        # Limpieza de carrito cuando se confirma pago
        pago_confirmado_por_estado = (
            estado_anterior != EstadoPedido.PAGADO and self.estado == EstadoPedido.PAGADO
        )
        pago_confirmado_por_estado_pago = (
            estado_pago_anterior != EstadoPago.EXITOSO and self.estado_pago == EstadoPago.EXITOSO
        )

        if pago_confirmado_por_estado or pago_confirmado_por_estado_pago:
            _limpiar_carrito_usuario(self.usuario)

    # --- Conciliación de pago PayPal ---
    def conciliar_pago(self):
        """
        Verifica en PayPal el estado real de la order/capture asociado a transaction_id,
        y actualiza estado_pago/estado. Sella last_reconciled_at.
        """
        if self.metodo_pago != MetodoPago.ONLINE:
            return "Omitido: método no es PayPal."
        if not self.transaction_id:
            return "Sin transaction_id: no se puede conciliar."

        try:
            token = get_paypal_access_token()
            data = paypal_get_order(self.transaction_id, token)
        except Exception as e:
            return f"Error al consultar PayPal: {e}"

        status = str(data.get("status", "")).upper()
        capture_status = None
        try:
            capture_status = (
                data.get("purchase_units", [{}])[0]
                .get("payments", {})
                .get("captures", [{}])[0]
                .get("status", "")
                .upper()
            )
        except Exception:
            pass

        with transaction.atomic():
            if status == "COMPLETED" or capture_status == "COMPLETED":
                self.estado_pago = EstadoPago.EXITOSO
                if self.estado == EstadoPedido.PENDIENTE:
                    self.estado = EstadoPedido.PAGADO
                self.last_reconciled_at = timezone.now()
                self.save(update_fields=["estado_pago", "estado", "last_reconciled_at"])
                return "COMPLETED"

            elif status in ("VOIDED", "CANCELLED") or capture_status in ("DECLINED", "FAILED"):
                self.estado_pago = (
                    EstadoPago.REEMBOLSADO if self.estado_pago == EstadoPago.EXITOSO else EstadoPago.FALLIDO
                )
                if self.estado not in (EstadoPedido.CANCELADO, EstadoPedido.ENTREGADO):
                    self.estado = EstadoPedido.CANCELADO
                self.last_reconciled_at = timezone.now()
                self.save(update_fields=["estado_pago", "estado", "last_reconciled_at"])
                return capture_status or status or "FAILED"

            else:
                self.estado_pago = EstadoPago.PENDIENTE
                self.last_reconciled_at = timezone.now()
                self.save(update_fields=["estado_pago", "last_reconciled_at"])
                return capture_status or status or "PENDING"


class PedidoItem(models.Model):
    pedido          = models.ForeignKey(Pedido, related_name='items', on_delete=models.CASCADE)
    producto        = models.ForeignKey('Producto', on_delete=models.CASCADE)
    cantidad        = models.PositiveIntegerField()
    # ✅ quitar max_length (no existe en DecimalField)
    precio_unitario = models.DecimalField(max_digits=8, decimal_places=2)

    def subtotal(self):
        return self.cantidad * self.precio_unitario

    def __str__(self):
        return f"{self.cantidad} x {self.producto.nombre} (Pedido #{self.pedido.id})"


class DetallePedido(models.Model):
    pedido          = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="detalles")
    producto        = models.ForeignKey(Producto, on_delete=models.CASCADE)
    cantidad        = models.PositiveIntegerField()
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2)

    @property
    def subtotal(self):
        return self.cantidad * self.precio_unitario


class Pago(models.Model):
    id                 = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pedido             = models.OneToOneField(Pedido, on_delete=models.CASCADE)
    metodo             = models.CharField(max_length=20, choices=MetodoPago.choices)
    monto              = models.DecimalField(max_digits=12, decimal_places=2)
    estado             = models.CharField(max_length=20, choices=EstadoPago.choices, default=EstadoPago.PENDIENTE)
    fecha_pago         = models.DateTimeField(auto_now_add=True)
    transaccion_ref    = models.CharField(max_length=255, blank=True, null=True)
    respuesta_pasarela = models.JSONField(blank=True, null=True)


class Reserva(models.Model):
    usuario           = models.ForeignKey(Usuario, on_delete=models.CASCADE)
    fecha_evento      = models.DateField()
    cantidad_personas = models.PositiveIntegerField(blank=True, null=True)
    notas             = models.TextField(blank=True, null=True)
    pedido            = models.OneToOneField(Pedido, on_delete=models.SET_NULL, null=True, blank=True)


class ChatbotFAQ(models.Model):
    pregunta       = models.TextField()
    respuesta      = models.TextField()
    palabras_clave = models.TextField(blank=True)

    def __str__(self):
        return self.pregunta


class Notificacion(models.Model):
    usuario        = models.ForeignKey(Usuario, on_delete=models.CASCADE)
    pedido         = models.ForeignKey(Pedido, on_delete=models.CASCADE)
    asunto         = models.CharField(max_length=150)
    cuerpo         = models.TextField()
    enviado        = models.BooleanField(default=False)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_envio    = models.DateTimeField(blank=True, null=True)

    def __str__(self):
        return f"Notificación a {self.usuario.email}"


class Slider(models.Model):
    titulo     = models.CharField(max_length=100, blank=True)
    imagen     = models.ImageField(upload_to='sliders/')
    es_visible = models.BooleanField(default=True)
    orden      = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['orden']

    def __str__(self):
        return self.titulo or f"Slider {self.id}"


class ProcesoElaboracion(models.Model):
    titulo         = models.CharField(max_length=100)
    descripcion    = models.TextField()
    imagen         = models.ImageField(upload_to='quienes_somos/')
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.titulo


class Carrito(models.Model):
    usuario = models.OneToOneField('Usuario', on_delete=models.CASCADE, related_name='carrito')
    creado  = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Carrito de {self.usuario.nombre_completo}"


class CarritoItem(models.Model):
    carrito  = models.ForeignKey(Carrito, on_delete=models.CASCADE, related_name='items')
    producto = models.ForeignKey('Producto', on_delete=models.CASCADE)
    cantidad = models.PositiveIntegerField(default=1)

    def subtotal(self):
        return self.cantidad * self.producto.precio_unitario

    def __str__(self):
        return f"{self.cantidad} x {self.producto.nombre}"


class PedidoReserva(Pedido):
    class Meta:
        proxy = True
        verbose_name = 'Reserva'
        verbose_name_plural = 'Reservas (Pedidos Pendientes)'


# ================================================================
# AUDITORÍA
# ================================================================

class AuditAction(models.TextChoices):
    LOGIN   = "login", "Login"
    PAYMENT = "payment", "Pago"
    EXPORT  = "export", "Exportación"
    OTHER   = "other", "Otro"
    CREATE  = "create", "Creación"
    UPDATE  = "update", "Actualización"
    DELETE  = "delete", "Eliminación"


class AuditLog(models.Model):
    user        = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="audit_logs")
    session_key = models.CharField(max_length=40, blank=True)
    ip_address  = models.GenericIPAddressField(null=True, blank=True)
    user_agent  = models.TextField(blank=True)

    action = models.CharField(max_length=20, choices=AuditAction.choices)
    notes  = models.JSONField(default=dict, blank=True)

    path   = models.CharField(max_length=500, blank=True)
    method = models.CharField(max_length=10, blank=True)

    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["action", "created_at"]),
            models.Index(fields=["user", "created_at"]),
        ]
        verbose_name = "Evento de auditoría"
        verbose_name_plural = "Auditoría"

    def __str__(self):
        who = self.user.email if self.user else "anon"
        return f"[{self.created_at:%Y-%m-%d %H:%M}] {who} · {self.action}"


def _notes_json_safe(obj):
    """Utilidad para sanear datos a JSON si lo necesitas en otros puntos."""
    if obj is None:
        return None
    if isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, Decimal):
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
        return [_notes_json_safe(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): _notes_json_safe(v) for k, v in obj.items()}
    try:
        return str(obj)
    except Exception:
        return repr(obj)


# --- ALERTAS INTERNAS PARA ADMIN ------------------------------------------------

class AlertaAdmin(models.Model):
    EVENTO_CHOICES = [
        ('pedido_creado', 'Pedido creado'),
        ('pago_exitoso', 'Pago exitoso'),
        ('reserva_cancelada', 'Reserva cancelada'),
    ]

    pedido      = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='alertas_admin')
    usuario     = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='alertas_admin')
    evento      = models.CharField(max_length=30, choices=EVENTO_CHOICES)
    resumen     = models.CharField(max_length=255)
    detalle     = models.TextField(blank=True)
    atendido    = models.BooleanField(default=False, db_index=True)
    creado_en   = models.DateTimeField(auto_now_add=True, db_index=True)

    # Contacto rápido
    telefono    = models.CharField(max_length=20, blank=True)
    email       = models.EmailField(blank=True)
    nombre_cli  = models.CharField(max_length=150, blank=True)
    total       = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        ordering = ('-creado_en',)
        indexes = [
            models.Index(fields=['atendido', 'creado_en']),
            models.Index(fields=['evento', 'creado_en']),
        ]
        verbose_name = "Alerta para Admin"
        verbose_name_plural = "Alertas para Admin"

    def __str__(self):
        return f"[{self.get_evento_display()}] Pedido #{self.pedido_id} · {self.usuario.email}"
