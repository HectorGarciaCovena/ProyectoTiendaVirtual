import pytest
from django.urls import reverse
from django.contrib.auth import get_user_model
from app_tienda.factories import PedidoFactory

@pytest.mark.django_db
def test_admin_historial_link_renders(client, admin_client):
    # admin_client ya autenticado como superuser (si no, crea uno)
    pedido = PedidoFactory()
    url = reverse("admin:app_tienda_pedido_changelist")
    resp = admin_client.get(url)
    assert resp.status_code == 200
    # solo valida que el listado carga; pruebas del link detalladas en otra vista si quieres
