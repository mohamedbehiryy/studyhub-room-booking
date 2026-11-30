from app.features.filters import filter_rooms
from app.models import Room

ROOMS = [
    Room(id="r-1", name="A 008", building="A", capacity=30, equipment=["projector", "whiteboard"]),
    Room(id="r-2", name="A 101", building="A", capacity=12, equipment=["whiteboard"]),
    Room(id="r-3", name="B 003", building="B", capacity=20, equipment=["projector"]),
    Room(id="r-4", name="B 110", building="B", capacity=8, equipment=[]),
]


def ids(rooms):
    return [room.id for room in rooms]


def test_min_capacity_keeps_big_enough_rooms():
    assert ids(filter_rooms(ROOMS, min_capacity=20)) == ["r-1", "r-3"]


def test_min_capacity_includes_exact_match():
    assert ids(filter_rooms(ROOMS, min_capacity=30)) == ["r-1"]


def test_building_ignores_upper_and_lower_case():
    assert ids(filter_rooms(ROOMS, building="a")) == ["r-1", "r-2"]
    assert ids(filter_rooms(ROOMS, building="B")) == ["r-3", "r-4"]


def test_equipment_needs_all_listed_items():
    assert ids(filter_rooms(ROOMS, equipment=["projector", "whiteboard"])) == ["r-1"]


def test_equipment_single_item():
    assert ids(filter_rooms(ROOMS, equipment=["projector"])) == ["r-1", "r-3"]


def test_equipment_ignores_upper_and_lower_case():
    assert ids(filter_rooms(ROOMS, equipment=["Projector"])) == ["r-1", "r-3"]


def test_empty_filters_are_ignored():
    assert ids(filter_rooms(ROOMS)) == ["r-1", "r-2", "r-3", "r-4"]
    assert ids(filter_rooms(ROOMS, building="", equipment=[])) == ["r-1", "r-2", "r-3", "r-4"]


def test_filters_work_together():
    result = filter_rooms(ROOMS, min_capacity=10, building="a", equipment=["whiteboard"])
    assert ids(result) == ["r-1", "r-2"]


def test_no_match_gives_empty_list():
    assert filter_rooms(ROOMS, min_capacity=1000) == []


def test_input_list_is_not_changed():
    before = list(ROOMS)
    filter_rooms(ROOMS, min_capacity=20)
    assert ROOMS == before


ALL_IDS = ["r-1", "r-2", "r-3", "r-4"]


def test_building_with_surrounding_spaces_matches():
    assert ids(filter_rooms(ROOMS, building=" a ")) == ["r-1", "r-2"]


def test_building_only_spaces_is_ignored():
    assert ids(filter_rooms(ROOMS, building="   ")) == ALL_IDS


def test_building_uses_casefold():
    rooms = [Room(id="r-9", name="S 1", building="Straße", capacity=10)]
    assert ids(filter_rooms(rooms, building="STRASSE")) == ["r-9"]


def test_equipment_item_with_spaces_matches():
    assert ids(filter_rooms(ROOMS, equipment=[" projector "])) == ["r-1", "r-3"]


def test_equipment_empty_item_is_dropped():
    assert ids(filter_rooms(ROOMS, equipment=["projector", ""])) == ids(
        filter_rooms(ROOMS, equipment=["projector"])
    )


def test_equipment_only_blank_items_is_ignored():
    assert ids(filter_rooms(ROOMS, equipment=["  "])) == ALL_IDS
    assert ids(filter_rooms(ROOMS, equipment="")) == ALL_IDS


def test_equipment_comma_separated_string():
    assert ids(filter_rooms(ROOMS, equipment="projector, whiteboard")) == ids(
        filter_rooms(ROOMS, equipment=["projector", "whiteboard"])
    )


def test_equipment_string_with_trailing_comma():
    assert ids(filter_rooms(ROOMS, equipment="projector,")) == ids(
        filter_rooms(ROOMS, equipment=["projector"])
    )


def test_equipment_repeated_items_have_no_extra_effect():
    assert ids(filter_rooms(ROOMS, equipment=["projector", "projector"])) == ids(
        filter_rooms(ROOMS, equipment=["projector"])
    )


def test_min_capacity_zero_returns_all_rooms():
    assert ids(filter_rooms(ROOMS, min_capacity=0)) == ALL_IDS


def test_equipment_no_room_has_returns_empty_list():
    assert filter_rooms(ROOMS, equipment=["sauna"]) == []
