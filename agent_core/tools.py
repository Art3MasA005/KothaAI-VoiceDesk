"""Tool specs the LLM sees (OpenAI function-calling format). Names match backend run_tool."""

from __future__ import annotations

from typing import Any


def _fn(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


TOOL_SPECS: list[dict[str, Any]] = [
    _fn(
        "verify_caller",
        "Verify the customer owns an order. Required before any order detail or change. Call "
        "it only once the customer has said both the order number and the 4 phone digits; "
        "every wrong try uses one of 3 attempts.",
        {
            "order_id": {"type": "string", "description": "Order number, e.g. DB-10234"},
            "phone_last4": {
                "type": "string",
                "description": "Last 4 digits of the customer's phone number, exactly as the "
                "customer said them. Never guess or fill in digits they have not said.",
            },
        },
        ["order_id", "phone_last4"],
    ),
    _fn(
        "get_order_status",
        "Status, items, total and courier status of the verified order.",
        {},
        [],
    ),
    _fn(
        "search_knowledge",
        "Look up shop policy (returns, delivery charges and times, cash on delivery, payment, "
        "warranty, contact hours, order changes). No verification needed.",
        {"query": {"type": "string", "description": "The customer's question"}},
        ["query"],
    ),
    _fn(
        "search_products",
        "Find products in the shop's catalog: names, current price (after any discount), "
        "discount, free delivery and whether in stock. No verification needed. Use for "
        "questions about products, prices or availability.",
        {
            "query": {
                "type": "string",
                "description": "Product words in English or Bangla, e.g. 't-shirt', 'earbuds', "
                "'চাল'. Translate Banglish to English words.",
            },
            "category": {"type": "string", "enum": ["clothing", "electronics", "grocery"]},
        },
        [],
    ),
    _fn(
        "get_offers",
        "Current sales and offers (discounts, free delivery) and when they end. No "
        "verification needed. Use for questions about sales, offers, discounts or free "
        "delivery right now.",
        {},
        [],
    ),
    _fn(
        "prepare_action",
        "Propose a change to the verified order. Changes nothing; returns a summary to read "
        "back and an action_id for commit_action.",
        {
            "type": {
                "type": "string",
                "enum": ["confirm_cod", "cancel_order", "change_address", "change_item_quantity"],
            },
            "params": {
                "type": "object",
                "description": 'change_address: {"address": "..."}; cancel_order: optional '
                '{"reason": "..."}; confirm_cod: {}; change_item_quantity: '
                '{"product_id": integer from get_order_status, "qty": 0..10}. '
                "Quantity 0 removes one item; only unpaid COD before shipping.",
            },
        },
        ["type"],
    ),
    _fn(
        "commit_action",
        "Apply a prepared change, only after the customer clearly said yes to its read-back.",
        {"action_id": {"type": "string"}},
        ["action_id"],
    ),
    _fn(
        "request_otp",
        "Email a 6-digit code to the customer's address on file. Call it as soon as a verified "
        "customer asks to change the address: no code exists until this call returns ok. "
        "The code never comes back to you.",
        {},
        [],
    ),
    _fn(
        "verify_otp",
        "Check the 6-digit code the customer received by email.",
        {"code": {"type": "string", "description": "The 6 digits the customer reads out"}},
        ["code"],
    ),
    _fn(
        "request_approval",
        "Submit a refund, partial refund or discount request for a staff member to decide. "
        "Changes nothing on the order; the customer hears back from staff.",
        {
            "type": {"type": "string", "enum": ["refund", "partial_refund", "discount"]},
            "amount_bdt": {
                "type": "integer",
                "description": "Taka asked for; omit for a full refund",
            },
            "reason": {"type": "string", "description": "Why, in the customer's words"},
        },
        ["type", "reason"],
    ),
    _fn(
        "request_human",
        "Hand the conversation to a human staff member.",
        {"reason": {"type": "string", "description": "Short reason, in the customer's words"}},
        ["reason"],
    ),
]

TOOL_NAMES = frozenset(spec["function"]["name"] for spec in TOOL_SPECS)
