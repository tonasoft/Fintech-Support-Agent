import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import agent_service

router = APIRouter(prefix="/api", tags=["agent"])


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    events: list


@router.post("/chat", response_model=ChatResponse)
def post_chat(body: ChatRequest):
    session_id = body.session_id or str(uuid.uuid4())
    try:
        reply, events = agent_service.handle_user_message(session_id, body.message)
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return ChatResponse(session_id=session_id, reply=reply, events=events)
