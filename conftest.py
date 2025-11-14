# conftest.py (en la raíz, junto a manage.py)
import pytest
from django.contrib.auth import get_user_model
from django.test import Client

# conftest.py  (en la raíz del proyecto o dentro de app_tienda/tests/)
import pytest

@pytest.fixture(autouse=True)
def _auth_backend(settings):
    settings.AUTHENTICATION_BACKENDS = ['django.contrib.auth.backends.ModelBackend']


@pytest.fixture
def user_factory(db):
    """
    Crea usuarios de tu modelo custom con defaults sensatos.
    """
    def make_user(**kwargs):
        User = get_user_model()
        data = {
            "email": kwargs.pop("email", "user@example.com"),
            "nombre_completo": kwargs.pop("nombre_completo", "Usuario Prueba"),
            "password": kwargs.pop("password", "password123"),
        }
        data.update(kwargs)
        return User.objects.create_user(**data)
    return make_user

@pytest.fixture
def admin_user(db):
    """
    Sobrescribe el fixture de pytest-django para tu modelo custom.
    """
    User = get_user_model()
    email = "admin@example.com"
    try:
        return User.objects.get(email=email)
    except User.DoesNotExist:
        return User.objects.create_superuser(
            email=email,
            nombre_completo="Admin",
            password="password123",
        )

@pytest.fixture
def admin_client(admin_user):
    """
    Cliente ya autenticado como admin.
    """
    c = Client()
    c.force_login(admin_user)
    return c
