"""Fake login: the shared get_current_user() dependency.

Temporary development stub. The caller says who they are with the X-User-Id
header and we look that ID up in the shared data layer. When Team 5 delivers
real login this dependency will be replaced, but it must keep returning an
app.models.User so features don't change.
"""

from typing import Optional

from fastapi import Depends, Header, HTTPException

from app.data.layer import DataLayer, get_data_layer
from app.models import User


def get_current_user(
    x_user_id: Optional[str] = Header(default=None),
    data: DataLayer = Depends(get_data_layer),
) -> User:
    """Return the logged-in User, or raise 401.

    Missing, empty, whitespace-only or unknown X-User-Id gives 401. The user's ID
    and role always come from the data layer, never from the request body.
    """
    user_id = (x_user_id or "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="Missing X-User-Id header")

    record = data.get_user(user_id)
    if record is None:
        raise HTTPException(status_code=401, detail="Unknown user")

    # R0 specifies dicts; accept a User model too.
    return User.model_validate(record)
