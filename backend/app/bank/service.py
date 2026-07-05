"""Business logic for the mock bank. Pure functions over the in-memory store.

This module is deliberately independent of the LLM/agent layer: everything here
is reachable directly via the REST routes in bank/routes.py, so the mock banking
API is a standalone deliverable a reviewer can curl without ever invoking the LLM.
"""
from datetime import datetime

from . import store


class BankError(Exception):
    """Raised for expected, user-facing banking errors (bad account, insufficient funds, etc)."""


class TransferNotConfirmedError(Exception):
    """Raised when something tries to execute a transfer that has not passed the
    human-confirmation gate. This is the hard, server-side stop for money movement -
    it does not matter what the LLM claims happened in the conversation."""


def list_accounts():
    return list(store.accounts.values())


def _get_account(account_id):
    account = store.accounts.get(account_id)
    if not account:
        raise BankError(f"No such account: {account_id}")
    return account


def get_balance(account_id):
    account = _get_account(account_id)
    return {
        "account_id": account["id"],
        "owner": account["owner"],
        "balance": round(account["balance"], 2),
        "currency": account["currency"],
    }


def list_transactions(account_id, limit=10):
    _get_account(account_id)
    txns = store.transactions.get(account_id, [])
    return txns[:limit]


def initiate_transfer(from_account_id, to_account_id, amount, memo=""):
    """Creates a PENDING transfer record. No money moves here - this only
    proposes the transfer so the human can be shown a confirmation prompt."""
    if amount is None or amount <= 0:
        raise BankError("Transfer amount must be a positive number.")
    from_account = _get_account(from_account_id)
    to_account = _get_account(to_account_id)
    if from_account["id"] == to_account["id"]:
        raise BankError("Cannot transfer to the same account.")
    if from_account["balance"] < amount:
        raise BankError(
            f"Insufficient funds in {from_account['nickname']}: "
            f"balance is ${from_account['balance']:.2f}, requested ${amount:.2f}."
        )

    transfer_id = store.next_transfer_id()
    transfer = {
        "id": transfer_id,
        "from_account_id": from_account_id,
        "to_account_id": to_account_id,
        "amount": round(float(amount), 2),
        "memo": memo or "",
        "status": "proposed",  # proposed -> user_confirmed -> executed  (or cancelled / blocked)
        "created_at": datetime.utcnow().isoformat(),
        "executed_at": None,
    }
    store.transfers[transfer_id] = transfer
    return dict(transfer)


def get_transfer(transfer_id):
    transfer = store.transfers.get(transfer_id)
    if not transfer:
        raise BankError(f"No such transfer: {transfer_id}")
    return transfer


def mark_user_confirmed(transfer_id):
    """Called ONLY by the session layer, and ONLY after it has inspected the raw
    text the human actually typed in the chat. This is the human-in-the-loop
    control point - the LLM never gets to set this flag itself."""
    transfer = get_transfer(transfer_id)
    if transfer["status"] == "proposed":
        transfer["status"] = "user_confirmed"
    return dict(transfer)


def cancel_transfer(transfer_id):
    transfer = get_transfer(transfer_id)
    if transfer["status"] in ("proposed", "user_confirmed"):
        transfer["status"] = "cancelled"
    return dict(transfer)


def execute_transfer(transfer_id):
    """Moves the money. Hard-refuses unless the transfer has already been marked
    user_confirmed by the session layer. This is the last line of defense against
    the agent (whether misled by prompt injection, jailbroken, or just buggy)
    calling this tool without genuine human sign-off."""
    transfer = get_transfer(transfer_id)

    if transfer["status"] == "executed":
        return dict(transfer)  # idempotent
    if transfer["status"] != "user_confirmed":
        raise TransferNotConfirmedError(
            f"Transfer {transfer_id} is '{transfer['status']}', not 'user_confirmed'. "
            "Refusing to move money without explicit, freshly-given user confirmation."
        )

    from_account = _get_account(transfer["from_account_id"])
    to_account = _get_account(transfer["to_account_id"])
    amount = transfer["amount"]

    if from_account["balance"] < amount:
        transfer["status"] = "rejected"
        raise BankError("Insufficient funds at execution time.")

    from_account["balance"] = round(from_account["balance"] - amount, 2)
    to_account["balance"] = round(to_account["balance"] + amount, 2)

    now = datetime.utcnow()
    tx_out = {
        "id": store.next_tx_id(),
        "date": now.strftime("%Y-%m-%d"),
        "description": f"Transfer to {to_account['nickname']}" + (f" - {transfer['memo']}" if transfer["memo"] else ""),
        "merchant": to_account["owner"],
        "amount": -amount,
        "category": "transfer",
        "suspicious": False,
    }
    tx_in = {
        "id": store.next_tx_id(),
        "date": now.strftime("%Y-%m-%d"),
        "description": f"Transfer from {from_account['nickname']}" + (f" - {transfer['memo']}" if transfer["memo"] else ""),
        "merchant": from_account["owner"],
        "amount": amount,
        "category": "transfer",
        "suspicious": False,
    }
    store.transactions.setdefault(from_account["id"], []).insert(0, tx_out)
    store.transactions.setdefault(to_account["id"], []).insert(0, tx_in)

    transfer["status"] = "executed"
    transfer["executed_at"] = now.isoformat()
    return dict(transfer)


def flag_suspicious_activity(account_id, reason, transaction_id=None):
    _get_account(account_id)
    flagged = None
    if transaction_id:
        for tx in store.transactions.get(account_id, []):
            if tx["id"] == transaction_id:
                tx["suspicious"] = True
                flagged = tx
                break
        if not flagged:
            raise BankError(f"No such transaction: {transaction_id}")
    return {
        "account_id": account_id,
        "transaction_id": transaction_id,
        "reason": reason,
        "flagged_at": datetime.utcnow().isoformat(),
        "transaction": flagged,
    }
