import os
from pathlib import Path
from typing import List, Optional, Dict
import json
from app.models import Room, User, Booking, BlockedTime

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class DataLayer:
    def __init__(self, source: Optional[str] = None, data_dir: Optional[Path] = None):
        if source is None:
            source = os.getenv("DATA_SOURCE", "fake")
        if source not in ("fake", "real"):
            raise ValueError(f"Invalid source: {source}. Must be 'fake' or 'real'.")
        self.source = source
        self.data_dir = Path(data_dir) if data_dir else BASE_DIR / "data" / "fake"
        self._saved_bookings: Dict[str, Booking] = {}

    def _check_real_source(self):
        if self.source == "real":
            raise NotImplementedError("Real data source is not implemented.")

    def _load_json(self, filename: str) -> list:
        self._check_real_source()
        file_path = self.data_dir / filename
        if not file_path.exists():
            return []
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def list_rooms(self) -> List[Room]:
        raw = self._load_json("rooms.json")
        return [Room(**r) for r in raw]

    def get_room(self, room_id: str) -> Optional[Room]:
        for room in self.list_rooms():
            if room.id == room_id:
                return room
        return None

    def list_users(self) -> List[User]:
        raw = self._load_json("users.json")
        return [User(**u) for u in raw]

    def get_user(self, user_id: str) -> Optional[User]:
        for user in self.list_users():
            if user.id == user_id:
                return user
        return None

    def list_blocked_times(self, room_id: Optional[str] = None) -> List[BlockedTime]:
        raw = self._load_json("blocked_times.json")
        result = [BlockedTime(**b) for b in raw]
        if room_id is not None:
            result = [b for b in result if b.room_id == room_id]
        return result

    def save_booking(self, booking: Booking) -> Booking:
        self._check_real_source()
        self._saved_bookings[booking.id] = booking
        return booking

    def list_bookings(self, room_id: Optional[str] = None, user_id: Optional[str] = None) -> List[Booking]:
        raw = self._load_json("bookings.json")
        fixture_bookings = {b["id"]: Booking(**b) for b in raw}
        
        all_bookings = {**fixture_bookings, **self._saved_bookings}
        
        result = list(all_bookings.values())
        if room_id is not None:
            result = [b for b in result if b.room_id == room_id]
        if user_id is not None:
            result = [b for b in result if b.user_id == user_id]
        return result

    def get_booking(self, booking_id: str) -> Optional[Booking]:
        if booking_id in self._saved_bookings:
            return self._saved_bookings[booking_id]
        for booking in self.list_bookings():
            if booking.id == booking_id:
                return booking
        return None


_data_layer = DataLayer()

def get_data_layer() -> DataLayer:
    return _data_layer