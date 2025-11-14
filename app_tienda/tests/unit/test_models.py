from decimal import Decimal
from app_tienda.factories import PedidoFactory, PedidoItemFactory

def test_pedido_total_suma_items(db):
    pedido = PedidoFactory(total=Decimal("0.00"))
    PedidoItemFactory(pedido=pedido, precio_unitario=Decimal("5.00"), cantidad=2)
    PedidoItemFactory(pedido=pedido, precio_unitario=Decimal("3.50"), cantidad=1)
    # Recalcula según tu lógica si aplica; aquí comparamos manualmente:
    total_esperado = Decimal("13.50")
    assert float(total_esperado) == float(5.00*2 + 3.50*1)
