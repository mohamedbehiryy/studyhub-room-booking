from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException

from app.models import Booking, User
from app.auth import get_current_user
from app.clock import now
from app.data.layer import DataLayer, get_data_layer

router = APIRouter()


def upcoming_bookings(data: DataLayer, user_id: str, current_time: datetime) -> list[Booking]:
    user_bookings = data.list_bookings(user_id=user_id)

    active_future_bookings = [
        b for b in user_bookings
        if b.status == "active" and b.start > current_time
    ]

    active_future_bookings.sort(key=lambda b: (b.start, b.id))

    return active_future_bookings


def cancel_booking(data: DataLayer, user: User, id: str, current_time: datetime) -> Booking:
    booking = data.get_booking(id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")

    if user.role != "admin" and booking.user_id != user.id:
        raise HTTPException(status_code=403, detail="Not allowed to cancel another user's booking")

    if booking.status == "cancelled":
        raise HTTPException(status_code=409, detail="Booking is already cancelled")

    if booking.start <= current_time:
        raise HTTPException(status_code=409, detail="Cannot cancel an already started or past booking")

    booking.status = "cancelled"
    return data.save_booking(booking)


@router.get("/bookings/me", response_model=list[Booking])
def get_my_bookings(
    user: User = Depends(get_current_user),
    current_time: datetime = Depends(now),
    data: DataLayer = Depends(get_data_layer),
):
    return upcoming_bookings(data, user.id, current_time)


@router.post("/bookings/{id}/cancel", response_model=Booking)
def cancel_my_booking(
    id: str,
    user: User = Depends(get_current_user),
    current_time: datetime = Depends(now),
    data: DataLayer = Depends(get_data_layer),
):
    return cancel_booking(data, user, id, current_time)