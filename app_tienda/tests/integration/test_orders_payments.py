from unittest.mock import patch
from django.urls import reverse
from app_tienda.factories import UsuarioFactory, CarritoFactory, CarritoItemFactory

@patch("app_tienda.views.get_paypal_access_token", return_value="DUMMY_TOKEN")
@patch("app_tienda.views.requests.post")
def test_iniciar_pago_paypal(mock_post, mock_token, client, db, settings):
    # Mock de la respuesta de PayPal (create order)
    approve_url = "https://paypal.test/approve/123"
    mock_post.return_value.json.return_value = {
        "links": [{"rel": "approve", "href": approve_url}]
    }

    user = UsuarioFactory()
    client.force_login(user)
    cart = CarritoFactory(usuario=user)
    CarritoItemFactory(carrito=cart, cantidad=1)

    # 1) Confirmar pedido online -> redirige internamente a iniciar_pago_paypal
    resp1 = client.post(reverse("confirmar_pedido"), {"metodo_pago": "online"})
    assert resp1.status_code == 302
    assert resp1["Location"].startswith("/paypal/pagar/")

    # 2) Seguir esa redirección interna -> ahora sí, redirige a la URL externa mockeada
    resp2 = client.get(resp1["Location"])
    assert resp2.status_code == 302
    assert resp2["Location"] == approve_url

    # Mocks llamados
    assert mock_token.called
    assert mock_post.called

    # Debe haberse guardado el pedido en sesión
    assert client.session.get("pedido_id") is not None


