
"""API for the unified studio companion profiles.

``GET /api/studios/companion/profiles`` returns every studio companion profile
(mission, relevant capability groups, default capabilities, extra tools) so the
frontend can drive the single shared ``StudioCompanionOverlay.vue`` without
hard-coding per-studio data.
"""

from fastapi import APIRouter, Depends

from backend.session import get_current_active_user
from backend.models import UserAuthDetails
from backend.studio_companion import list_profiles, STUDIO_COMPANION_PROFILES

router = APIRouter(
    prefix="/api/studios/companion",
    tags=["Studio Companion"],
    dependencies=[Depends(get_current_active_user)],
)


@router.get("/profiles")
def get_companion_profiles(current_user: UserAuthDetails = Depends(get_current_active_user)):
    """Return the canonical studio companion profiles."""
    return {"profiles": list_profiles()}


@router.get("/profiles/{profile_id}")
def get_companion_profile(profile_id: str, current_user: UserAuthDetails = Depends(get_current_active_user)):
    """Return one studio companion profile."""
    profile = STUDIO_COMPANION_PROFILES.get(profile_id.lower())
    if not profile:
        return {"profile": None}
    return {"profile": profile}
