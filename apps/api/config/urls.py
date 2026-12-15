from django.contrib import admin
from django.urls import path

from .api import api

handler404 = "core.errors.not_found_view"
handler500 = "core.errors.server_error_view"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", api.urls),
]
