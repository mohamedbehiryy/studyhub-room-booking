"""Test settings with the bookings and rooms apps installed.

The shared config.test_settings leaves every partner app out, so the tests
run with: python manage.py test bookings --settings=bookings.tests.settings
"""

from config.test_settings import *  # noqa: F403

INSTALLED_APPS = list(dict.fromkeys([*INSTALLED_APPS, "rooms", "bookings"]))  # noqa: F405
