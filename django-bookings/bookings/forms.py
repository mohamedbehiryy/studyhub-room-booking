"""Search forms; Django interprets local inputs in the active Berlin timezone."""

from datetime import datetime, timezone as datetime_timezone

from django import forms
from django.forms.utils import from_current_timezone

from .features.equipment import equipment_choices


class RoomSearchForm(forms.Form):
    q = forms.CharField(
        required=False,
        label="Room name or building",
        widget=forms.TextInput(
            attrs={"class": "form-input", "placeholder": "e.g. A012 or ITC2"}
        ),
    )


class FreeRoomSearchForm(RoomSearchForm):
    start = forms.DateTimeField(
        label="Start",
        help_text="Berlin local time",
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={"type": "datetime-local", "class": "form-input"},
        ),
    )
    end = forms.DateTimeField(
        label="End",
        help_text="Berlin local time",
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={"type": "datetime-local", "class": "form-input"},
        ),
    )

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start"), cleaned.get("end")
        # UTC comparison also handles explicit offsets across the autumn clock change.
        if (
            start
            and end
            and end.astimezone(datetime_timezone.utc)
            <= start.astimezone(datetime_timezone.utc)
        ):
            self.add_error("end", "End must be after start.")
        return cleaned


class BlankFriendlyIntegerField(forms.IntegerField):
    """Integer field that treats whitespace-only input as empty."""

    def to_python(self, value):
        if isinstance(value, str):
            value = value.strip()
        return super().to_python(value)


class RoomFilterForm(RoomSearchForm):
    """R9/R10: search plus capacity and building filters for the room list."""

    sort = forms.CharField(
        required=False,
        label="Sort by",
        widget=forms.Select(
            choices=[("name", "Name"), ("capacity", "Capacity (largest first)")],
            attrs={"class": "form-input"},
        ),
    )
    min_capacity = BlankFriendlyIntegerField(
        required=False,
        min_value=0,
        label="Minimum capacity",
        widget=forms.NumberInput(attrs={"class": "form-input", "min": "0"}),
    )
    building = forms.CharField(
        required=False,
        label="Building (exact)",
        widget=forms.TextInput(
            attrs={"class": "form-input", "placeholder": "e.g. ITC2"}
        ),
    )
    equipment = forms.MultipleChoiceField(
        required=False,
        label="Equipment (all selected)",
        choices=lambda: equipment_choices(),
        widget=forms.CheckboxSelectMultiple,
    )

class BookingForm(forms.Form):
    """S1-10: book one room on one day. Times are Berlin local time."""

    room_id = forms.CharField(
        max_length=10,
        label="Room ID",
        widget=forms.TextInput(attrs={"class": "form-input", "placeholder": "e.g. R001"}),
    )
    date = forms.DateField(
        label="Date",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date", "class": "form-input"}),
    )
    start_time = forms.TimeField(
        label="Start",
        help_text="Berlin local time",
        widget=forms.TimeInput(format="%H:%M", attrs={"type": "time", "class": "form-input"}),
    )
    end_time = forms.TimeField(
        label="End",
        help_text="Berlin local time, at most 2 hours after the start",
        widget=forms.TimeInput(format="%H:%M", attrs={"type": "time", "class": "form-input"}),
    )
    title = forms.CharField(
        required=False,
        max_length=200,
        label="Title",
        widget=forms.TextInput(attrs={"class": "form-input", "placeholder": "e.g. Exam prep"}),
    )

    def clean_room_id(self):
        return self.cleaned_data["room_id"].strip().upper()

    def clean(self):
        cleaned = super().clean()
        day = cleaned.get("date")
        for name in ("start_time", "end_time"):
            if day and cleaned.get(name):
                try:
                    # Raises for local times that don't exist or occur twice
                    # on the days the clocks change.
                    aware = from_current_timezone(datetime.combine(day, cleaned[name]))
                except forms.ValidationError as error:
                    self.add_error(name, error)
                else:
                    cleaned[name.removesuffix("_time")] = aware
        start, end = cleaned.get("start"), cleaned.get("end")
        if start and end and end <= start:
            self.add_error("end_time", "The end must be after the start.")
        return cleaned
