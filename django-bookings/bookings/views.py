"""Session-authenticated R7/R8 search and R4/R5 booking pages using the shared StudyHub template."""

from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .dependencies import (
    SearchIntegrationPending,
    get_booking_service,
    get_conflict_checker,
    get_data_layer,
)
from .features.equipment import get_room_equipment
from .features.filters import filter_rooms
from .features.my_bookings import (
    BookingCancellationConflictError,
    BookingCancellationForbiddenError,
    BookingNotFoundError,
    cancel_booking_for_user,
    list_upcoming_bookings,
)
from .features.search import find_free_rooms, search_rooms
from .features.sorting import sort_rooms
from .forms import BookingForm, FreeRoomSearchForm, RoomFilterForm
BERLIN = ZoneInfo("Europe/Berlin")


@login_required
@require_GET
def index(request):
    form = RoomFilterForm(request.GET)
    rooms, integration_error = None, None
    if form.is_valid():
        try:
            rooms = search_rooms(get_data_layer(), form.cleaned_data["q"])
            equipment = form.cleaned_data["equipment"]
            rooms = filter_rooms(
                rooms,
                form.cleaned_data["min_capacity"],
                form.cleaned_data["building"],
                equipment,
                get_room_equipment(room.id for room in rooms) if equipment else None,
            )
            rooms = sort_rooms(rooms, form.cleaned_data["sort"])
        except SearchIntegrationPending as exc:
            integration_error = str(exc)
    return render(
        request,
        "bookings/search.html",
        {
            "form": form,
            "rooms": rooms,
            "free_search": False,
            "integration_error": integration_error,
        },
        status=503 if integration_error else 200,
    )


@login_required
@require_GET
def free_rooms(request):
    # A first visit is an unbound form. Submitting missing times displays errors.
    form = FreeRoomSearchForm(request.GET if request.GET else None)
    rooms, integration_error = None, None
    with timezone.override(BERLIN):
        if form.is_bound and form.is_valid():
            try:
                rooms = find_free_rooms(
                    get_data_layer(),
                    form.cleaned_data["start"],
                    form.cleaned_data["end"],
                    get_conflict_checker(),
                    form.cleaned_data["q"],
                )
            except SearchIntegrationPending as exc:
                integration_error = str(exc)
    return render(
        request,
        "bookings/search.html",
        {
            "form": form,
            "rooms": rooms,
            "free_search": True,
            "integration_error": integration_error,
        },
        status=503 if integration_error else 200,
    )


@login_required
@require_http_methods(["GET", "POST"])
def book(request):
    """S1-10: book a room for the logged-in user."""
    with timezone.override(BERLIN):
        if request.method == "POST":
            form = BookingForm(request.POST)
            if form.is_valid():
                try:
                    service = get_booking_service()
                except SearchIntegrationPending:
                    return _render_book(request, form, unavailable=True)
                data = form.cleaned_data
                try:
                    # The user always comes from the session, never from the form.
                    service.create_booking(
                        request.user, data["room_id"], data["start"], data["end"], data["title"]
                    )
                except service.BookingError as error:
                    form.add_error(None, str(error))
                else:
                    messages.success(
                        request,
                        f"Room {data['room_id']} is booked for {data['start']:%a %d %b %Y}, "
                        f"{data['start']:%H:%M}–{data['end']:%H:%M}.",
                    )
                    return redirect("bookings:book")
        else:
            form = BookingForm(initial={"room_id": request.GET.get("room", "")})
        return _render_book(request, form)


def _render_book(request, form, unavailable=False):
    return render(
        request,
        "bookings/book.html",
        {"form": form, "unavailable": unavailable},
        status=503 if unavailable else 200,
    )


@never_cache
@login_required
@require_GET
def my_bookings(request):
    bookings, integration_error = None, None
    now = timezone.now()
    with timezone.override(BERLIN):
        try:
            bookings = list_upcoming_bookings(get_data_layer(), request.user, now=now)
        except SearchIntegrationPending as exc:
            integration_error = str(exc)
    return render(
        request,
        "bookings/my_bookings.html",
        {
            "bookings": bookings,
            "integration_error": integration_error,
        },
        status=503 if integration_error else 200,
    )


@never_cache
@login_required
@require_POST
def cancel_booking(request, booking_id):
    now = timezone.now()
    with timezone.override(BERLIN):
        try:
            cancel_booking_for_user(get_data_layer(), request.user, booking_id, now=now)
        except SearchIntegrationPending:
            return HttpResponse("Booking service is temporarily unavailable.", status=503)
        except BookingNotFoundError:
            return HttpResponse("Booking not found.", status=404)
        except BookingCancellationForbiddenError:
            return HttpResponse("You do not have permission to cancel this booking.", status=403)
        except BookingCancellationConflictError as exc:
            return HttpResponse(str(exc), status=409)
    messages.success(request, "Booking cancelled.")
    return redirect("bookings:my_bookings")
