"""Deprecated shim delegating to Team 4's ``load_room_data`` command.

Team 1 no longer writes into Team 4's room tables directly. This wrapper stays
temporarily so external callers that still invoke ``load_rooms`` (such as
Team 6's ``analytics_feedback/test_partner_integration.py``) keep working until
they drop the redundant call.
"""

from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand

DEFAULT_DATA_DIR = (
    Path(__file__).resolve().parents[4]
    / "Teams Documentations"
    / "Team 4 Room Administration"
    / "json"
)


class Command(BaseCommand):
    help = "Deprecated: delegates to Team 4's load_room_data command."

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            type=Path,
            default=DEFAULT_DATA_DIR / "rooms.json",
            help="Deprecated. Passes this file's directory to Team 4's load_room_data.",
        )

    def handle(self, *args, **options):
        path = Path(options["path"])
        data_dir = path if path.is_dir() else path.parent
        self.stdout.write(
            self.style.WARNING(
                "load_rooms is deprecated; use Team 4's `load_room_data --dir ...` instead."
            )
        )
        call_command("load_room_data", dir=str(data_dir), stdout=self.stdout, stderr=self.stderr)
