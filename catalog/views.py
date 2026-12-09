from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import generics, mixins, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import HasPerm, IsStaffRole
from catalog import services
from catalog.models import Category, Collection, Coupon, InventoryMovement, Product
from catalog.serializers import (
    AdjustSerializer,
    CategorySerializer,
    CollectionSerializer,
    CouponSerializer,
    MovementSerializer,
    ProductSerializer,
)
from core.pagination import capped
from core.viewsets import AuditedModelViewSet


class CategoryViewSet(AuditedModelViewSet):
    audit_name = "categories"
    read_permission = IsStaffRole
    write_permission = HasPerm("catalog:write")
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    pagination_class = capped(1000)


class CollectionViewSet(AuditedModelViewSet):
    audit_name = "collections"
    read_permission = IsStaffRole
    write_permission = HasPerm("catalog:write")
    queryset = Collection.objects.all()
    serializer_class = CollectionSerializer
    pagination_class = capped(1000)


class CouponViewSet(AuditedModelViewSet):
    audit_name = "coupons"
    read_permission = HasPerm("coupons:write")
    write_permission = HasPerm("coupons:write")
    queryset = Coupon.objects.all()
    serializer_class = CouponSerializer
    pagination_class = capped(1000)


class ProductViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin,
    mixins.DestroyModelMixin, viewsets.GenericViewSet,
):
    queryset = Product.objects.prefetch_related("variants", "collections")
    serializer_class = ProductSerializer
    pagination_class = capped(2000)

    def get_permissions(self):
        return [IsStaffRole() if self.request.method == "GET" else HasPerm("catalog:write")()]

    def destroy(self, request, *args, **kwargs):
        try:
            services.delete_product(request.user, self.get_object())
        except services.DeleteRefused as exc:
            return Response({"message": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def get_object(self):
        try:
            return super().get_object()
        except DjangoValidationError as exc:  # The ID in the URL isn't a valid UUID.
            raise Http404 from exc


class InventoryAdjustView(APIView):
    permission_classes = [HasPerm("inventory:write")]

    def post(self, request):
        s = AdjustSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        services.adjust_stock(request.user, d["product_id"], d["variant_id"], d["delta"], d["reason"])
        return Response({"ok": True})


class MovementList(generics.ListAPIView):
    permission_classes = [HasPerm("inventory:write")]
    serializer_class = MovementSerializer
    pagination_class = capped(1000)

    def get_queryset(self):
        rows = InventoryMovement.objects.all()
        product_id = self.request.query_params.get("productId")
        return rows.filter(product_id=product_id) if product_id else rows
