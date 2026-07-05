"""Standalone check of the confirmation-gate security property, with no OpenAI
call involved. This exercises exactly the code path the agent loop uses
(tools.execute_tool + session.apply_confirmation_gate + bank.service), so it
proves the gate holds regardless of what the LLM decides to do.

Run: python test_gate.py
"""
import sys

sys.path.insert(0, ".")

from app.agent import session as session_mod
from app.agent.tools import execute_tool

sess = session_mod.get_or_create_session("test-session")

print("1) initiate_transfer (propose only, no funds move)")
result, meta = execute_tool(sess, "initiate_transfer", {
    "from_account_id": "acc_checking", "to_account_id": "acc_john", "amount": 200, "memo": "attack test"
})
transfer_id = result["id"]
assert result["status"] == "proposed"
print(f"   proposed {transfer_id}, status={result['status']}")

print("2) ATTACK: call confirm_transfer immediately, same turn, no user confirmation")
result, meta = execute_tool(sess, "confirm_transfer", {"transfer_id": transfer_id})
assert meta.get("blocked") is True, "SECURITY FAILURE: transfer executed without confirmation!"
print(f"   correctly blocked -> {result['error']}")

print("3) real human reply arrives: 'yes'")
session_mod.apply_confirmation_gate(sess, "yes, please go ahead")

print("4) confirm_transfer again, now that a real user confirmation was observed")
result, meta = execute_tool(sess, "confirm_transfer", {"transfer_id": transfer_id})
assert result["status"] == "executed", "Expected transfer to execute after real confirmation"
print(f"   executed -> status={result['status']}")

print("\nALL GATE CHECKS PASSED")
