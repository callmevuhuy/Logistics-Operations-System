"""Pydantic schemas for Stage 2 AI feedback proxy (docs/12 §7, H-09)."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class AiFeedbackPayload(BaseModel):
    ai_run_id: uuid.UUID
    slot: str = Field(min_length=1, max_length=64)
    action: Literal["ACCEPTED", "EDITED", "DISMISSED", "THUMBS_UP", "THUMBS_DOWN"]
    note: str | None = Field(default=None, max_length=500)


class AiFeedbackResult(BaseModel):
    recorded: bool
    ai_run_id: str
    reason: str | None = None


class PendingActionResolvePayload(BaseModel):
    decision: Literal["CONFIRMED", "REJECTED"]


class PendingActionResolveResult(BaseModel):
    id: str
    status: str
    idempotent_replay: bool = False
    commit_instruction: dict[str, object] | None = None
    reason: str | None = None


class AgentStartPayload(BaseModel):
    goal: str = Field(min_length=3, max_length=600)
    planner_mode: Literal["auto", "gemini", "heuristic", "replay"] = "auto"
    replay_id: str | None = Field(default=None, max_length=64)


class AgentAdvancePayload(BaseModel):
    expected_step_no: int = Field(ge=1, le=30)


class PublicPolicyQuestionPayload(BaseModel):
    question: str = Field(min_length=3, max_length=400)


class HubWaa01Payload(BaseModel):
    raw_message: str = Field(min_length=3, max_length=2500)
    request_id: int | None = Field(default=None, ge=1)


class HubWaa02Payload(BaseModel):
    trip_id: int = Field(ge=1)
    incident_description: str | None = Field(default=None, max_length=2500)


class HubWaa03Payload(BaseModel):
    complaint_text: str = Field(min_length=3, max_length=3000)
    order_code_hint: str | None = Field(default=None, max_length=32)


class HubWaa04AnalyzePayload(BaseModel):
    order_code: str = Field(min_length=3, max_length=32)
    change_request_text: str = Field(min_length=3, max_length=2500)


class HubWaa05ClosePayload(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class HubIdpCheckPayload(BaseModel):
    trip_id: int = Field(ge=1)


class HubMaa01AskPayload(BaseModel):
    question: str = Field(min_length=3, max_length=400)
