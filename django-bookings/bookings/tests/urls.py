"""Test-only URL wiring. Shared production URLs remain owned by Behiry/Team 5."""

from django.urls import include, path
from config.urls import urlpatterns as shared_patterns

urlpatterns = [path("bookings/", include("bookings.urls")), *shared_patterns]
