"""The Settings page: which Ollama model each agent uses. Everything runs on this computer.

Choices are written to .env. There are no API keys and no outside services.
webapp.py's middleware already refuses other hosts and pages without our header.

Saving a choice and testing a model need a login with the "admin" role (see access.py): saving writes
.env, and a test loads a model onto the one graphics card. Reading the choices and the model list
stays open: they show model names only, change nothing, and /api/info already shows the model.

Error messages: only reasons from a fixed list are shown on the page. Anything else (an operating
system error can name files and folders) is written to the console window and the page gets a plain line.
"""
import logging
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import access
import llm
import model_catalogue

WEB = Path(__file__).resolve().parents[1] / "web"
router = APIRouter()
admin_only = Depends(access.require("admin"))


class Choice(BaseModel):
    agent: str = Field(max_length=20)                 # an agent, or "all"
    model: str = Field(min_length=1, max_length=120)


class Model(BaseModel):
    model: str = Field(default="", max_length=120)


# reasons llm.py gives that are fixed text, safe to show as they are
SAFE_REASONS = {
    "unknown agent",
    "that model name has characters that are not allowed",
    "cloud models send text outside this computer; choose a downloaded model",
    "a setting cannot contain a line break",
    "only models on this computer are allowed",
    "could not reach Ollama (is it running?)",
    "the reply was not in the form asked for",
    "the reply did not have the fields asked for",
    "error 404: that model is not downloaded (run: ollama pull <model>)",
}
HTTP_ERROR = re.compile(r"error (\d{3}): ")


def plain_reason(reason, fallback):
    """`reason` if it is one of the fixed reasons above; otherwise log it here and give `fallback`."""
    reason = str(reason)
    if reason in SAFE_REASONS:
        return reason
    code = HTTP_ERROR.match(reason)
    if code:
        return f"Ollama answered with error {code.group(1)}"
    logging.warning("settings page: %s", reason[:300])
    return fallback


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
        raise HTTPException(400, plain_reason(error, "that model name cannot be used"))
    except OSError as error:
        logging.warning("settings page: could not save the choice (%s)", type(error).__name__)
        raise HTTPException(500, "The choice could not be saved. Check that the .env file can be written.")
    access.audit("settings_changed", who, body.agent)
    return state()


@router.post("/api/settings/models")
def models():
    """What is downloaded in Ollama now, plus the built-in list (always)."""
    try:
        live, error = llm.models(), ""
    except ValueError as problem:
        live, error = [], plain_reason(problem, "could not get the list of models from Ollama")
    others = [name for name in model_catalogue.KNOWN if name not in live]
    return {"models": live, "known": others, "checked": model_catalogue.CHECKED, "error": error}


@router.post("/api/settings/test")
def test(body: Model, who=admin_only):
    if not body.model.strip():
        return {"ok": False, "message": "choose a model first"}
    try:
        result = llm.test(body.model.strip())
    except ValueError as error:
        return {"ok": False, "message": plain_reason(error, "that model cannot be tested")}
    if not result.get("ok"):
        result = {"ok": False, "message": plain_reason(result.get("message", ""), "the model did not answer properly")}
    return result
