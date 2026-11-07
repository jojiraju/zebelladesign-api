from django.urls import path
from rest_framework.routers import SimpleRouter

from catalog import views

router = SimpleRouter(trailing_slash=False)
router.register("categories", views.CategoryViewSet, basename="category")
router.register("collections", views.CollectionViewSet, basename="collection")
router.register("coupons", views.CouponViewSet, basename="coupon")
router.register("products", views.ProductViewSet, basename="product")

urlpatterns = [
    path("inventory", views.InventoryAdjustView.as_view()),
    path("inventory/movements", views.MovementList.as_view()),
    *router.urls,
]
