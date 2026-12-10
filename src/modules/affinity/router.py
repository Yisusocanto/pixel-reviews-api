from fastapi import APIRouter

from src.modules.affinity.dependencies import AffinityServiceDep
from src.modules.affinity.schemas import GameCircleResponse, UserAffinityResponse
from src.modules.auth.dependencies import CurrentUserDep
from src.modules.games.dependencies import GameServiceDep
from src.modules.users.dependencies import UserServiceDep

router = APIRouter(tags=["Affinity"])


@router.get("/users/{username}/affinity", response_model=UserAffinityResponse)
async def get_user_affinity(
    username: str,
    current_user: CurrentUserDep,
    user_service: UserServiceDep,
    affinity_service: AffinityServiceDep,
):
    target_user = await user_service.get_user(username)
    return await affinity_service.get_user_affinity(
        current_user=current_user, target_user=target_user
    )


@router.get("/games/{game_slug}/circle", response_model=GameCircleResponse)
async def get_game_circle(
    game_slug: str,
    current_user: CurrentUserDep,
    game_service: GameServiceDep,
    affinity_service: AffinityServiceDep,
):
    game = await game_service.get_game_detail(game_slug)
    return await affinity_service.get_game_circle(current_user=current_user, game_id=game.id)
