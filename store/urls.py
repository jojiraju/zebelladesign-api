from django.urls import path, re_path

from store.views import auth, cart, catalog, checkout, forms, orders, payments, unsubscribe
from store.views.base import StoreNotFound

urlpatterns = [
    path("auth/register", auth.RegisterView.as_view()),
    path("auth/login", auth.LoginView.as_view()),
    path("auth/me", auth.MeView.as_view()),
    path("auth/logout", auth.LogoutView.as_view()),
    path("auth/password-reset", auth.PasswordResetView.as_view()),
    path("auth/password-reset/confirm", auth.PasswordResetConfirmView.as_view()),
    path("auth/resend-verification", auth.ResendVerificationView.as_view()),
    path("me/profile", auth.ProfileView.as_view()),
    path("catalog/products", catalog.ProductsView.as_view()),
    path("catalog/categories", catalog.CategoriesView.as_view()),
    path("catalog/collections", catalog.CollectionsView.as_view()),
    path("products/by-ids", catalog.ProductsByIdsView.as_view()),
    path("content/settings", catalog.DocumentView.as_view(key="store_settings")),
    path("content/homepage", catalog.DocumentView.as_view(key="homepage")),
    path("content/banners", catalog.BannersView.as_view()),
    path("content/advertisements", catalog.AdvertisementsView.as_view()),
    path("content/testimonials", catalog.TestimonialsView.as_view()),
    path("cart", cart.CartView.as_view()),
    path("cart/quote", cart.QuoteView.as_view()),
    path("checkout", checkout.CheckoutView.as_view()),
    path("checkout/verify", payments.VerifyView.as_view()),
    path("payments/razorpay-webhook", payments.RazorpayWebhookView.as_view()),
    path("checkout/retry", checkout.RetryView.as_view()),
    path("orders", orders.OrdersView.as_view()),
    path("orders/track", orders.TrackView.as_view()),
    path("orders/<str:order_id>", orders.OrderDetailView.as_view()),
    path("contact", forms.ContactView.as_view()),
    path("newsletter", forms.NewsletterView.as_view()),
    path("newsletter/unsubscribe", unsubscribe.unsubscribe),
    re_path(r"^.*$", StoreNotFound.as_view()),
]
