from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("razorpay/webhook/", views.razorpay_webhook_view, name="razorpay_webhook"),
]
