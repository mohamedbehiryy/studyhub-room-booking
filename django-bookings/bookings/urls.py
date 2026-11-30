from django.urls import path

from . import views

app_name = "bookings"
urlpatterns = [
    path("", views.index, name="index"),
    path("free/", views.free_rooms, name="free"),
    path("book/", views.book, name="book"),
    path("my/", views.my_bookings, name="my_bookings"),
    path("<str:booking_id>/cancel/", views.cancel_booking, name="cancel"),
]
