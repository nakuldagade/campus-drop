from django.conf import settings
from django.contrib import admin
from django.urls import path

from .api import api

handler404 = "core.errors.not_found_view"
handler500 = "core.errors.server_error_view"

urlpatterns = [path("api/v1/", api.urls)]
if settings.ADMIN_ENABLED:
    urlpatterns.insert(0, path("admin/", admin.site.urls))
