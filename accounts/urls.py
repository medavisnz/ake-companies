from django.urls import path

from . import views

urlpatterns = [
    path("healthz", views.healthz, name="healthz"),
    path("sign-in/", views.sign_in, name="login"),
    path("sign-in/development/", views.dev_sign_in, name="dev-login"),
    path("sign-out/", views.sign_out, name="logout"),
    path("users/", views.user_list, name="user-list"),
    path("users/<int:pk>/", views.user_detail, name="user-detail"),
]
