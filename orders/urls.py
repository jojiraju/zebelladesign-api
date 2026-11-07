from django.urls import path

from orders.views import OrderDetail, OrderList

urlpatterns = [
    path("orders", OrderList.as_view()),
    path("orders/<str:order_id>", OrderDetail.as_view()),
]
