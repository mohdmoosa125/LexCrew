"""The Settings page: which Ollama model each agent uses. Everything runs on this computer.

Choices are written to .env. There are no API keys and no outside services.
webapp.py's middleware already refuses other hosts and pages without our header.

Saving a choice and testing a model need a login with the "admin" role (see access.py): saving writes
.env, and a test loads a model onto the one graphics card. Reading the choices and the model list
stays open: they show model names only, change nothing, and /api/info already shows the model.
"""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import access
import llm
import model_catalogue

WEB = Path(__file__).parent / "web"
router = APIRouter()
admin_only = Depends(access.require("admin"))


class Choice(BaseModel):
    agent: str = Field(max_length=20)                 # an agent, or "all"
    model: str = Field(min_length=1, max_length=120)


class Model(BaseModel):
    model: str = Field(default="", max_length=120)


def state():
    agents = [{"id": agent, "name": name, "does": does, "model": llm.settings(agent)["model"]}
              for agent, (name, does) in llm.AGENTS.items()]
    return {"agents": agents, "default_model": llm.DEFAULT_MODEL}


@router.get("/settings")
def page():
    return FileResponse(WEB / "settings.html")


@router.get("/settings.js")
def script():
    return FileResponse(WEB / "settings.js", media_type="text/javascript")


@router.get("/api/settings")
def read():
    return state()


@router.post("/api/settings/agent")
def choose(body: Choice, who=admin_only):
    if body.agent != "all" and body.agent not in llm.AGENTS:
        raise HTTPException(400, "unknown agent")
    try:
        for agent in llm.AGENTS if body.agent == "all" else [body.agent]:
            llm.choose(agent, body.model.strip())
    except ValueError as error:
        raise HTTPException(400, str(error))
    access.audit("settings_changed", who, body.agent)
    return state()


@router.post("/api/settings/models")
def models():
    """What is downloaded in Ollama now, plus the built-in list (always)."""
    try:
        live, error = llm.models(), ""
    except ValueError as problem:
        live, error = [], str(problem)
    others = [name for name in model_catalogue.KNOWN if name not in live]
    return {"models": live, "known": others, "checked": model_catalogue.CHECKED, "error": error}


@router.post("/api/settings/test")
def test(body: Model, who=admin_only):
    try:
        return llm.test(body.model.strip())
    except ValueError as error:
        return {"ok": False, "message": str(error) if body.model.strip() else "choose a model first"}
