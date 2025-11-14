from django.urls import path, include
from django.contrib import admin
from . import views
from .views import (
    login_view, logout_view, registro_view, perfil_usuario, api_categorias,
    api_productos, api_usuario_detalle, quienes_somos_view, exportar_excel, exportar_pdf,
    privacy_view, terms_view, alertas_admin_poll, alertas_admin_marcar_atendida)

urlpatterns = [
    path('', views.home, name='home'),
    path('productos/', views.productos_redirect, name='productos'),
    path('productos/<int:categoria_id>/', views.productos_por_categoria, name='productos_por_categoria'),

    path('login/', login_view, name='login'),
    path('logout/', logout_view, name='logout'),
    path('registro/', registro_view, name='registro'),
    path('perfil/', perfil_usuario, name='perfil_usuario'),

    path('api/categorias/', api_categorias, name='api_categorias'),
    path('api/productos/', api_productos, name='api_productos'),
    path('api/usuario/<int:id>/', api_usuario_detalle, name='api_usuario_detalle'),

    path('quienes-somos/', quienes_somos_view, name='quienes_somos'),

    path('carrito/', views.ver_carrito, name='ver_carrito'),
    path('carrito/agregar/<int:producto_id>/', views.agregar_al_carrito, name='agregar_al_carrito'),
    path('carrito/quitar/<int:item_id>/', views.quitar_del_carrito, name='quitar_del_carrito'),
    path('carrito/confirmar/', views.confirmar_pedido, name='confirmar_pedido'),
    path('carrito/actualizar/<int:item_id>/', views.actualizar_cantidad, name='actualizar_cantidad'),
    path('reservas/cancelar/<int:pedido_id>/', views.cancelar_reserva, name='cancelar_reserva'),

    path('paypal/pagar/<int:pedido_id>/', views.iniciar_pago_paypal, name='iniciar_pago_paypal'),
    path('paypal/success/', views.paypal_success, name='paypal_success'),
    path('paypal/cancel/', views.paypal_cancel, name='paypal_cancel'),

    path('mis-reservas/', views.mis_reservas, name='mis_reservas'),
    path('reservas/cambiar-pago/<int:pedido_id>/', views.cambiar_pago_paypal, name='cambiar_pago_paypal'),
    path('mis-pedidos/', views.mis_pedidos, name='mis_pedidos'),
    path("pedido/<int:pedido_id>/detalle/", views.pedido_detalle_modal, name="pedido_detalle_modal"),

    path('reportes/exportar/excel/', views.exportar_excel, name='exportar_excel'),
    path('reportes/exportar/pdf/', views.exportar_pdf, name='exportar_pdf'),

    path('legal/privacidad/', privacy_view, name='privacy'),
    path('legal/terminos/', terms_view, name='terms'),

    # Historial/auditoría por pedido (solo staff)
    path('auditoria/pedido/<int:pedido_id>/', views.timeline_pedido, name='timeline_pedido'),

    path('tienda/alertas/poll/', alertas_admin_poll, name='alertas_admin_poll'),
    path('tienda/alertas/marcar/', alertas_admin_marcar_atendida, name='alertas_admin_marcar_atendida'),

]