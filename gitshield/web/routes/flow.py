"""The flow page: where pull requests are stuck, and the recipes that move them on."""

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from gitshield.web.config import settings
from gitshield.web.flow import build_flow, writable_repos
from gitshield.web.recipes import RecipeRunner
from gitshield.web.routes.deps import db, gh

router = APIRouter()


class ModeBody(BaseModel):
    mode: Literal["off", "dry", "on"]


@router.get("/api/flow")
async def flow(request: Request) -> dict[str, Any]:
    runner: RecipeRunner = request.app.state.recipes
    return {**await build_flow(db(request), gh(request)), "runner": runner.status(),
            "local_enabled": bool(settings.projects_dir)}


@router.put("/api/repos/{owner}/{repo}/recipes/{recipe}")
async def set_recipe(request: Request, owner: str, repo: str,
                     recipe: Literal["ci_retry", "dependency_merge", "local_update"], body: ModeBody):
    store, runner = db(request), request.app.state.recipes
    # The name as GitHub spells it: the history and the pull requests are matched by it.
    wanted = f"{owner}/{repo}".lower()
    known = {n.lower(): n for n in writable_repos((await gh(request).list_repos())["repos"])}
    if wanted not in known and body.mode != "off":
        raise HTTPException(403, "Bu repoda yazma yetkin yok ya da repo arşivde.")
    name = known.get(wanted, f"{owner}/{repo}")
    if body.mode == "on" and store.recipe_mode(name, recipe) == "off":
        raise HTTPException(409, "Önce deneme modunda çalıştır, ne yapacağını gör, sonra aç.")
    store.set_recipe_mode(name, recipe, body.mode)
    if body.mode != "off":
        runner.trigger()
    return {"repo": name, "recipe": recipe, "mode": body.mode}
