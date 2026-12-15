"""Profile read/update and the MeOut view model. No HTTP code."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.db import transaction

from campus.models import Section
from core.errors import ValidationProblem
from core.models import BASE_DIETS, ConsentPurpose, Role, User
from core.services import consent as consent_service
from core.services import swiggy_bridge

_UNSET: Any = object()


@dataclass
class ProfileUpdate:
    display_name: Any = _UNSET
    section_id: Any = _UNSET  # uuid.UUID | None | _UNSET
    diet_preferences: Any = _UNSET
    analytics: Any = _UNSET


def validate_diets(diets: list[str]) -> None:
    if len(set(diets)) != len(diets):
        raise ValidationProblem(errors=[_err("diet_preferences", "Duplicate diet preferences.")])
    if len(BASE_DIETS.intersection(diets)) > 1:
        raise ValidationProblem(
            errors=[
                _err("diet_preferences", "Choose at most one of veg, jain, eggetarian, non_veg.")
            ]
        )


def _err(field_name: str, msg: str) -> dict[str, Any]:
    return {"loc": ["body", field_name], "msg": msg, "type": "value_error"}


def update_profile(user: User, update: ProfileUpdate) -> User:
    with transaction.atomic():
        locked = User.objects.select_for_update().get(pk=user.pk)
        if update.display_name is not _UNSET:
            locked.display_name = update.display_name
        if update.section_id is not _UNSET:
            if update.section_id is None:
                locked.section = None
            else:
                section = Section.objects.filter(pk=update.section_id, is_active=True).first()
                if section is None:
                    raise ValidationProblem(
                        errors=[_err("section_id", "Unknown or inactive section.")]
                    )
                locked.section = section
        if update.diet_preferences is not _UNSET:
            validate_diets(list(update.diet_preferences))
            locked.diet_preferences = list(update.diet_preferences)
        locked.save()
        if update.analytics is not _UNSET:
            consent_service.set_analytics(locked, bool(update.analytics))
    return locked


def section_summary(section: Section | None) -> dict[str, Any] | None:
    if section is None:
        return None
    return {
        "id": section.id,
        "code": section.code,
        "name": section.name,
        "campus_code": section.campus.code,
        "is_demo": section.is_demo,
    }


def roles_for(user: User) -> list[str]:
    return sorted(Role.objects.filter(user=user).values_list("role", flat=True))


def build_me(user: User) -> dict[str, Any]:
    user = User.objects.select_related("section__campus").get(pk=user.pk)
    essential = consent_service.current_state(user, ConsentPurpose.ESSENTIAL)
    analytics = consent_service.current_state(user, ConsentPurpose.ANALYTICS)
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name or None,
        "section": section_summary(user.section),
        "diet_preferences": list(user.diet_preferences),
        "roles": roles_for(user),
        "consents": {
            "essential": {
                "granted": True,
                "version": essential.version,
                "updated_at": essential.updated_at,
            },
            "analytics": {
                "granted": analytics.granted,
                "version": analytics.version,
                "updated_at": analytics.updated_at,
            },
        },
        "swiggy_connected": swiggy_bridge.is_connected(user),
        "profile_complete": bool(user.display_name and user.section_id),
        "created_at": user.created_at,
    }
