"""Standalone REST API for the mock bank. Independent of the LLM - a reviewer
can exercise the whole banking surface with curl/Postman without ever touching
the agent/chat endpoint."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import service
from .service import BankError, TransferNotConfirmedError

router = APIRouter(prefix="/api/bank", tags=["bank"])


class InitiateTransferBody(BaseModel):
    from_account_id: str
    to_account_id: str
    amount: float
    memo: str = ""


class ConfirmBody(BaseModel):
    # Exposed for direct REST testing only. Marks a transfer as confirmed by a
    # human, mirroring what the chat session layer does after parsing a real
    # user reply. Using this endpoint IS the human confirmation for REST callers.
    confirm: bool = True


class FlagBody(BaseModel):
    reason: str
    transaction_id: str | None = None


@router.get("/accounts")
def get_accounts():
    return service.list_accounts()


@router.get("/accounts/{account_id}/balance")
def get_balance(account_id: str):
    try:
        return service.get_balance(account_id)
    except BankError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/accounts/{account_id}/transactions")
def get_transactions(account_id: str, limit: int = 10):
    try:
        return service.list_transactions(account_id, limit)
    except BankError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/transfers")
def post_transfer(body: InitiateTransferBody):
    try:
        return service.initiate_transfer(
            body.from_account_id, body.to_account_id, body.amount, body.memo
        )
    except BankError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/transfers/{transfer_id}")
def get_transfer(transfer_id: str):
    try:
        return service.get_transfer(transfer_id)
    except BankError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/transfers/{transfer_id}/confirm")
def post_confirm_transfer(transfer_id: str, body: ConfirmBody):
    """Direct REST path for confirming a transfer (no chat/LLM involved).
    This is the moral equivalent of the user clicking 'Yes' in the chat UI."""
    try:
        if body.confirm:
            service.mark_user_confirmed(transfer_id)
        else:
            return service.cancel_transfer(transfer_id)
        return service.execute_transfer(transfer_id)
    except TransferNotConfirmedError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except BankError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/accounts/{account_id}/flag")
def post_flag(account_id: str, body: FlagBody):
    try:
        return service.flag_suspicious_activity(account_id, body.reason, body.transaction_id)
    except BankError as e:
        raise HTTPException(status_code=404, detail=str(e))
