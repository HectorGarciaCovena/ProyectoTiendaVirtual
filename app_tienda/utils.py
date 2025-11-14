import requests
from django.utils.timezone import localtime

def get_paypal_access_token():
    PAYPAL_CLIENT_ID = 'AS09xmbV5tXfYZCD60ZKWVTwSAXOtAiaiv5Oz1qgeiV9qIdLkvUov-9iC3nvdwIk3L3mC18ShVuUuqzy'
    PAYPAL_SECRET = 'EJUqdRWgwSGx1qD7hvyA2cSsQdvglCK7ARdbU8hnIbMfTRZqwk9-aq1yjolH_TI7wcd0ld4g3A4TT9A0'
    url = 'https://api-m.sandbox.paypal.com/v1/oauth2/token'

    response = requests.post(url, auth=(PAYPAL_CLIENT_ID, PAYPAL_SECRET),
                             headers={'Accept': 'application/json'},
                             data={'grant_type': 'client_credentials'})

    return response.json().get('access_token')

def verificar_estado_paypal(order_id):
    """
    Consulta a la API de PayPal el estado real de una orden.
    Retorna 'COMPLETED', 'PENDING', 'FAILED' o 'NOT_FOUND'.
    """
    access_token = get_paypal_access_token()
    url = f"https://api-m.sandbox.paypal.com/v2/checkout/orders/{order_id}"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {access_token}"
    }
    response = requests.get(url, headers=headers)
    if response.status_code == 200:
        data = response.json()
        return data.get("status", "NOT_FOUND")
    else:
        return "NOT_FOUND"

def enviar_email_simulado(asunto, mensaje, destinatario):
    print("📧 [Simulación de Email]")
    print(f"Asunto: {asunto}")
    print(f"Para: {destinatario}")
    print("Contenido:")
    print(mensaje)
    print("-" * 50)

def enviar_sms_simulado(numero, mensaje):
    print("📱 [Simulación de SMS]")
    print(f"Para: {numero}")
    print("Mensaje:")
    print(mensaje)
    print("-" * 50)

def enviar_notificaciones_pedido(pedido, usuario):
    nombre = usuario.nombre_completo  
    email = usuario.email
    telefono = usuario.telefono
    fecha = localtime(pedido.fecha_pedido).strftime('%d/%m/%Y %H:%M')

    asunto = "🔔 Confirmación de Pedido"
    mensaje = f"""\ 
Hola {nombre},

Tu pedido ha sido registrado exitosamente con estado: PENDIENTE.

🧾 Código del Pedido: #{pedido.id}
📅 Fecha: {fecha}
💲 Monto total: ${pedido.total}
💳 Método de pago: {pedido.metodo_pago.title()}

Puedes comunicarte con nosotros por el chat en caso de dudas.

Gracias por tu preferencia.
"""
    enviar_email_simulado(asunto, mensaje, email)

    sms = f"Pedido #{pedido.id} registrado. Estado: pendiente. Gracias por tu compra."
    enviar_sms_simulado(telefono, sms)

    # Notificación al administrador
    admin_email = "hectormgc.2385@gmail.com"
    asunto_admin = "📩 Nueva reserva/pedido recibida"
    mensaje_admin = f"El cliente {nombre} ha realizado un nuevo pedido #{pedido.id} con estado PENDIENTE."
    enviar_email_simulado(asunto_admin, mensaje_admin, admin_email)

def enviar_notificacion_confirmacion_pago(pedido):
    nombre = pedido.usuario.nombre_completo
    email = pedido.usuario.email
    telefono = pedido.usuario.telefono

    mensaje_cliente = (
        f"Hola {nombre}, tu pedido #{pedido.id} ha sido confirmado exitosamente con estado: PAGADO.\n\n"
        f"📦 Estamos preparando tu pedido y nos pondremos en contacto contigo pronto para coordinar la entrega.\n"
        f"Puedes escribirnos por el chat si deseas acelerar el proceso o resolver dudas.\n\n"
        "Gracias por tu preferencia."
    )

    enviar_email_simulado("✅ Pedido Confirmado", mensaje_cliente, email)

    mensaje_sms = f"Pedido #{pedido.id} confirmado y en preparación. ¡Gracias!"
    enviar_sms_simulado(telefono, mensaje_sms)

    # Notificar al administrador
    enviar_email_simulado(
        "📩 Pedido pagado con PayPal",
        f"Nuevo pedido pagado: #{pedido.id} por {nombre}. Método: {pedido.metodo_pago}. Total: ${pedido.total}",
        "hectormgc.2385@gmail.com"
    )

# ---- Alertas internas para Admin ------------------------------------------------
from .models import AlertaAdmin

def crear_alerta_admin(pedido, evento: str, detalle: str = ""):
    """
    Crea una alerta interna para el panel admin cuando ocurre un evento del pedido.
    evento ∈ {'pedido_creado', 'pago_exitoso', 'reserva_cancelada'}
    """
    try:
        usuario = pedido.usuario
        if evento == 'pedido_creado':
            resumen = f"Nuevo pedido #{pedido.id} ({pedido.metodo_pago}) por ${float(pedido.total):.2f}"
        elif evento == 'pago_exitoso':
            resumen = f"Pago exitoso · Pedido #{pedido.id} por ${float(pedido.total):.2f}"
        elif evento == 'reserva_cancelada':
            resumen = f"Reserva cancelada · Pedido #{pedido.id}"
        else:
            resumen = f"Evento '{evento}' · Pedido #{pedido.id}"

        # Evita duplicados básicos: misma combinación pedido/evento sin atender
        ya = AlertaAdmin.objects.filter(pedido=pedido, evento=evento, atendido=False).first()
        if ya:
            return ya

        return AlertaAdmin.objects.create(
            pedido=pedido,
            usuario=usuario,
            evento=evento,
            resumen=resumen[:255],
            detalle=(detalle or "")[:2000],
            telefono=usuario.telefono or "",
            email=usuario.email or "",
            nombre_cli=usuario.nombre_completo or "",
            total=pedido.total or 0,
        )
    except Exception as e:
        # No romper el flujo por alerta
        print(f"[WARN] crear_alerta_admin: {e}")
        return None
