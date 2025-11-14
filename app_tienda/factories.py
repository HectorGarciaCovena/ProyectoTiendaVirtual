# app_tienda/factories.py
import factory
from decimal import Decimal
from django.utils import timezone
from app_tienda.models import (
    Usuario, Producto, Categoria, Carrito, CarritoItem, Pedido, PedidoItem
)

class UsuarioFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Usuario

    email = factory.Sequence(lambda n: f"user{n}@example.com")
    nombre_completo = factory.Faker("name")
    password = factory.PostGenerationMethodCall("set_password", "Passw0rd!")
    # 👇 tu modelo usa este flag, no 'is_active'
    esta_activo = True

    # Si algún test necesita un admin explícito, crea otra factory:
    # class AdminFactory(UsuarioFactory):
    #     is_staff = True
    #     is_superuser = True

class CategoriaFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Categoria
    nombre = factory.Faker("word")
    es_visible = True

class ProductoFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Producto
    nombre = factory.Faker("sentence", nb_words=3)
    descripcion = factory.Faker("text", max_nb_chars=80)
    precio_unitario = Decimal("9.99")
    es_activo = True
    stock_habilitado = True
    categoria = factory.SubFactory(CategoriaFactory)

class CarritoFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Carrito
    usuario = factory.SubFactory(UsuarioFactory)

class CarritoItemFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = CarritoItem
    carrito = factory.SubFactory(CarritoFactory)
    producto = factory.SubFactory(ProductoFactory)
    cantidad = 1

class PedidoFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Pedido
    usuario = factory.SubFactory(UsuarioFactory)
    estado = "pendiente"
    estado_pago = "pendiente"
    metodo_pago = "contra_entrega"
    total = Decimal("9.99")
    fecha_pedido = factory.LazyFunction(timezone.now)

class PedidoItemFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = PedidoItem
    pedido = factory.SubFactory(PedidoFactory)
    producto = factory.SubFactory(ProductoFactory)
    cantidad = 1
    precio_unitario = Decimal("9.99")
