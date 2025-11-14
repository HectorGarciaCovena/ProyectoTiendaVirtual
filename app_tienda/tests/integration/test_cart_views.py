from django.urls import reverse
from app_tienda.factories import (
    UsuarioFactory, ProductoFactory, CarritoItemFactory
)

def test_agregar_al_carrito(client, db):
    user = UsuarioFactory()
    client.force_login(user)
    producto = ProductoFactory()

    url = reverse("agregar_al_carrito", args=[producto.id])
    resp = client.post(url, {"cantidad": 2}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["cantidad"] >= 2

def test_actualizar_cantidad(client, db):
    item = CarritoItemFactory(cantidad=1)
    client.force_login(item.carrito.usuario)

    url = reverse("actualizar_cantidad", args=[item.id])
    resp = client.post(url, {"cantidad": 3}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["cantidad"] == 3

def test_quitar_del_carrito(client, db):
    item = CarritoItemFactory(cantidad=1)
    client.force_login(item.carrito.usuario)

    url = reverse("quitar_del_carrito", args=[item.id])
    resp = client.post(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["removed"] is True
