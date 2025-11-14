# Middleware para exponer user e IP al hilo actual (para señales de auditoría)
import threading

_thread_locals = threading.local()

def get_current_user():
    return getattr(_thread_locals, "user", None)

def get_current_ip():
    return getattr(_thread_locals, "ip", None)

def _client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        # Puede venir "client, proxy1, proxy2"
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")

class CurrentUserMiddleware:
    """
    Guarda request.user y la IP en variables de hilo para que
    las señales (que no tienen acceso a request) puedan leerlo.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _thread_locals.user = getattr(request, "user", None)
        _thread_locals.ip = _client_ip(request)
        return self.get_response(request)

