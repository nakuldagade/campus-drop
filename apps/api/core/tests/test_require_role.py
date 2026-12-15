from types import SimpleNamespace

import pytest
from asgiref.sync import async_to_sync

from core.auth import require_role
from core.errors import Forbidden
from core.models import Role, User

pytestmark = pytest.mark.django_db


@require_role("marshal")
async def marshal_only(request: object) -> str:
    return "ok"


@require_role("student")
async def any_user(request: object) -> str:
    return "ok"


def _req(user: User) -> SimpleNamespace:
    return SimpleNamespace(auth=user)


def test_role_required(user: User) -> None:
    with pytest.raises(Forbidden):
        async_to_sync(marshal_only)(_req(user))
    Role.objects.create(user=user, role="admin")
    with pytest.raises(Forbidden):  # admin does not imply marshal
        async_to_sync(marshal_only)(_req(user))
    Role.objects.create(user=user, role="marshal")
    assert async_to_sync(marshal_only)(_req(user)) == "ok"


def test_student_means_any_signed_in_user(user: User) -> None:
    assert async_to_sync(any_user)(_req(user)) == "ok"
