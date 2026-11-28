"""Local AI copilot status and workflow endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.agents.ollama import check_ollama
from app.agents.schemas import AgentRequest, AgentResponse
from app.agents.supervisor import run_agent_workflow
from app.core.database import get_db

router = APIRouter(prefix="/api/v1/copilot", tags=["copilot"])


@router.get("/status")
def get_copilot_status() -> dict:
    return check_ollama()


@router.post("/chat", response_model=AgentResponse)
def chat_with_copilot(
    request: AgentRequest,
    db: Session = Depends(get_db),
) -> AgentResponse:
    return run_agent_workflow(db, request)
