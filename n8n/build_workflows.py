"""Builds the importable n8n workflows in n8n/workflows/ (run: python n8n/build_workflows.py).

Generated, not hand-edited, so the signature check is one shared file (verify_signature.js) and
cannot drift between workflows. A test fails when the committed JSON is out of date.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "workflows"
VERIFY_JS = (HERE / "verify_signature.js").read_text(encoding="utf-8")
VERIFY = "Verify signature"


def _id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"kothabot/{name}"))


def _node(name: str, type_: str, version: float, params: dict, x: int) -> dict:
    return {
        "id": _id(name + type_ + str(x)),
        "name": name,
        "type": type_,
        "typeVersion": version,
        "position": [x, 300],
        "parameters": params,
    }


def _signed_webhook(title: str, path: str, steps: list[dict]) -> dict:
    """Webhook -> Verify signature -> steps..., answering only after the last step succeeded, so
    a failed email or Telegram send reaches the backend as an error and is retried."""
    webhook = _node(
        "Webhook",
        "n8n-nodes-base.webhook",
        2,
        {
            "httpMethod": "POST",
            "path": path,
            "responseMode": "lastNode",
            "options": {"rawBody": True},
        },
        0,
    )
    webhook["webhookId"] = _id(path)
    verify = _node(VERIFY, "n8n-nodes-base.code", 2, {"jsCode": VERIFY_JS}, 240)
    nodes = [webhook, verify]
    for i, step in enumerate(steps, start=2):
        step["position"] = [240 * i, 300]
        nodes.append(step)
    connections = {
        a["name"]: {"main": [[{"node": b["name"], "type": "main", "index": 0}]]}
        for a, b in zip(nodes, nodes[1:], strict=False)
    }
    return _workflow(title, nodes, connections)


def _workflow(title: str, nodes: list[dict], connections: dict) -> dict:
    return {
        "name": title,
        "nodes": nodes,
        "connections": connections,
        "active": False,
        "settings": {"executionOrder": "v1"},
        "meta": {"templateCredsSetupCompleted": False},
    }


def otp_email() -> dict:
    send = _node(
        "Send code email",
        "n8n-nodes-base.emailSend",
        2.1,
        {
            "fromEmail": "Deshi Bazar <REPLACE_WITH_SENDER_ADDRESS>",
            "toEmail": "={{ $json.data.to_email }}",
            "subject": "Deshi Bazar: your verification code",
            "emailFormat": "text",
            "text": (
                "=Hello,\n\n"
                "Your Deshi Bazar verification code is {{ $json.data.code }}.\n\n"
                "It is valid for {{ $json.data.valid_minutes }} minutes. Never share it with "
                "anyone, including our staff. If you did not ask for this code, you can ignore "
                "this email.\n\nDeshi Bazar"
            ),
            "options": {"appendAttribution": False},  # no "sent with n8n" footer
        },
        480,
    )
    return _signed_webhook("KothaBot - OTP email", "kothabot-otp", [send])


def summary_email() -> dict:
    send = _node(
        "Send summary email",
        "n8n-nodes-base.emailSend",
        2.1,
        {
            "fromEmail": "Deshi Bazar <REPLACE_WITH_SENDER_ADDRESS>",
            "toEmail": "={{ $json.data.to_email }}",
            "subject": "Deshi Bazar: summary of your conversation",
            "emailFormat": "text",
            "text": (
                "=Hello,\n\n"
                "Here is a summary of your conversation with Deshi Bazar support:\n\n"
                "{{ $json.data.summary }}\n\n"
                "Order: {{ $json.data.order_id }}\n"
                "{{ $json.data.follow_up_needed ? 'A team member will follow up with you.' : '' }}"
                "\n\nDeshi Bazar"
            ),
            "options": {"appendAttribution": False},  # no "sent with n8n" footer
        },
        480,
    )
    return _signed_webhook("KothaBot - summary email", "kothabot-summary", [send])


def approval_email() -> dict:
    send = _node(
        "Send decision email",
        "n8n-nodes-base.emailSend",
        2.1,
        {
            "fromEmail": "Deshi Bazar <REPLACE_WITH_SENDER_ADDRESS>",
            "toEmail": "={{ $json.data.to_email }}",
            "subject": "Deshi Bazar: decision on your request",
            "emailFormat": "text",
            "text": (
                "=Hello,\n\n"
                "Your {{ String($json.data.type).replace('_', ' ') }} request of "
                "BDT {{ $json.data.amount_bdt }} for order {{ $json.data.order_id }} was "
                "{{ $json.data.status }}.\n\n"
                "{{ $json.data.status === 'approved' ? 'We will follow up with the next steps "
                "soon.' : 'If you have any questions, please contact us.' }}\n\nDeshi Bazar"
            ),
            "options": {"appendAttribution": False},  # no "sent with n8n" footer
        },
        480,
    )
    return _signed_webhook("KothaBot - approval decision email", "kothabot-approval", [send])


def order_decision_email() -> dict:
    send = _node(
        "Send order decision email",
        "n8n-nodes-base.emailSend",
        2.1,
        {
            "fromEmail": "Deshi Bazar <REPLACE_WITH_SENDER_ADDRESS>",
            "toEmail": "={{ $json.data.to_email }}",
            "subject": "={{ $json.data.decision === 'confirmed' ? "
            "'Deshi Bazar: your order ' + $json.data.order_id + ' is confirmed' : "
            "'Deshi Bazar: your order ' + $json.data.order_id + ' was cancelled' }}",
            "emailFormat": "text",
            "text": (
                "=Hello,\n\n"
                "{{ $json.data.decision === 'confirmed' ? "
                "'Good news: your order ' + $json.data.order_id + ' (total BDT ' + "
                "$json.data.total_bdt + ') is confirmed. Please pay in cash when it is "
                "delivered.' : "
                "'Sorry, your order ' + $json.data.order_id + ' has been cancelled.' + "
                "($json.data.reason ? '\\n\\nReason: ' + $json.data.reason : '') }}"
                "\n\nIf you have any questions, please contact us.\n\nDeshi Bazar"
            ),
            "options": {"appendAttribution": False},  # no "sent with n8n" footer
        },
        480,
    )
    return _signed_webhook("KothaBot - order decision email", "kothabot-order-decision", [send])


def handoff_alert() -> dict:
    send = _node(
        "Telegram alert",
        "n8n-nodes-base.telegram",
        1.2,
        {
            "resource": "message",
            "operation": "sendMessage",
            "chatId": "REPLACE_WITH_TELEGRAM_CHAT_ID",
            # HTML mode with the customer-written reason escaped, so it cannot inject markup and
            # an underscore or asterisk cannot make Telegram reject the message.
            "text": (
                "=Handoff #{{ $json.data.ticket_id }} ({{ $json.data.channel }})\n"
                "Order: {{ $json.data.order_id || 'not verified' }}\n"
                "Reason: {{ String($json.data.reason).replace(/&/g, '&amp;')"
                ".replace(/</g, '&lt;').replace(/>/g, '&gt;') }}"
            ),
            "additionalFields": {"appendAttribution": False, "parse_mode": "HTML"},
        },
        480,
    )
    return _signed_webhook("KothaBot - handoff alert", "kothabot-handoff", [send])


def keep_alive() -> dict:
    trigger = _node(
        "Every 10 minutes",
        "n8n-nodes-base.scheduleTrigger",
        1.2,
        {"rule": {"interval": [{"field": "minutes", "minutesInterval": 10}]}},
        0,
    )
    ping = _node(
        "GET /health",
        "n8n-nodes-base.httpRequest",
        4.2,
        {"method": "GET", "url": "REPLACE_WITH_BACKEND_URL/health", "options": {"timeout": 30000}},
        240,
    )
    connections = {
        trigger["name"]: {"main": [[{"node": ping["name"], "type": "main", "index": 0}]]}
    }
    return _workflow("KothaBot - keep-alive", [trigger, ping], connections)


def order_alert() -> dict:
    send = _node(
        "Telegram order notification",
        "n8n-nodes-base.telegram",
        1.2,
        {
            "resource": "message",
            "operation": "sendMessage",
            "chatId": "REPLACE_WITH_OWNER_CHAT_ID",
            "text": "={{ String($json.data.message).replace(/&/g, '&amp;')"
            ".replace(/</g, '&lt;').replace(/>/g, '&gt;') }}",
            "additionalFields": {"appendAttribution": False, "parse_mode": "HTML"},
        },
        480,
    )
    flow = _signed_webhook("KothaBot - new order alert", "kothabot-order", [send])
    # Owner-requested customer details must not become n8n execution logs.
    flow["settings"].update(
        saveDataSuccessExecution="none", saveDataErrorExecution="none", saveManualExecutions=False
    )
    return flow


def owner_reply() -> dict:
    flow = order_alert()
    flow["name"] = "KothaBot - owner command reply"
    hook = flow["nodes"][0]
    hook["parameters"]["path"] = "kothabot-owner-reply"
    hook["webhookId"] = _id("kothabot-owner-reply")
    flow["nodes"][-1]["parameters"]["text"] = (
        "={{ String($json.data.text).replace(/&/g, '&amp;')"
        ".replace(/</g, '&lt;').replace(/>/g, '&gt;') }}"
    )
    return flow


def owner_inbox() -> dict:
    """Separate opt-in inbox: no public tunnel or Telegram token on the local shop."""
    table = {"__rl": True, "mode": "list", "value": "REPLACE_WITH_OWNER_INBOX_TABLE_ID"}
    trigger = _node(
        "Owner Telegram messages",
        "n8n-nodes-base.telegramTrigger",
        1.5,
        {
            "updates": ["message"],
            "additionalFields": {
                "chatIds": "REPLACE_WITH_OWNER_CHAT_ID",
                "userIds": "REPLACE_WITH_OWNER_USER_ID",
            },
        },
        0,
    )
    trigger["webhookId"] = _id("owner-telegram-messages")
    normalize = _node(
        "Authorize owner",
        "n8n-nodes-base.code",
        2,
        {
            "mode": "runOnceForAllItems",
            "jsCode": (HERE / "owner_update.js").read_text(encoding="utf-8"),
        },
        240,
    )
    queue = _node(
        "Queue owner update",
        "n8n-nodes-base.dataTable",
        1.1,
        {
            "resource": "row",
            "operation": "upsert",
            "dataTableId": table,
            "matchType": "allConditions",
            "filters": {
                "conditions": [
                    {
                        "keyName": "update_id",
                        "condition": "eq",
                        "keyValue": "={{ $json.update_id }}",
                    }
                ]
            },
            "columns": {
                "mappingMode": "defineBelow",
                "value": {
                    field: "={{ $json." + field + " }}"
                    for field in (
                        "update_id",
                        "sender_id",
                        "chat_id",
                        "text",
                        "reply_order_id",
                        "forwarded",
                        "done",
                    )
                },
            },
        },
        480,
    )
    read = _node(
        "Read pending commands",
        "n8n-nodes-base.dataTable",
        1.1,
        {
            "resource": "row",
            "operation": "get",
            "dataTableId": table,
            "filters": {"conditions": [{"keyName": "done", "condition": "isFalse"}]},
            "returnAll": False,
            "limit": 10,
            "orderBy": True,
            "orderByColumn": "createdAt",
            "orderByDirection": "ASC",
        },
        480,
    )
    # An empty table still needs to answer the signed poll with {updates: []}.
    read["alwaysOutputData"] = True
    wrap = _node(
        "Return command batch",
        "n8n-nodes-base.code",
        2,
        {
            "mode": "runOnceForAllItems",
            "jsCode": """const updates = $input.all()
  .map(i => i.json).filter(r => Number.isSafeInteger(r.update_id))
  .map(r => ({update_id:r.update_id,sender_id:r.sender_id,chat_id:r.chat_id,
    text:r.text,reply_order_id:r.reply_order_id || null,forwarded:r.forwarded}));
return [{json:{updates}}];""",
        },
        720,
    )
    poll = _signed_webhook("Owner poll", "kothabot-owner-poll", [read, wrap])
    ack_check = _node(
        "Validate acknowledgement",
        "n8n-nodes-base.code",
        2,
        {
            "mode": "runOnceForAllItems",
            "jsCode": """const id=$input.first().json.data?.update_id;
if (!Number.isSafeInteger(id) || id < 0) throw new Error('Invalid acknowledgement');
return [{json:{update_id:id}}];""",
        },
        480,
    )
    ack_row = _node(
        "Acknowledge command",
        "n8n-nodes-base.dataTable",
        1.1,
        {
            "resource": "row",
            "operation": "update",
            "dataTableId": table,
            "matchType": "allConditions",
            "filters": {
                "conditions": [
                    {
                        "keyName": "update_id",
                        "condition": "eq",
                        "keyValue": "={{ $json.update_id }}",
                    }
                ]
            },
            "columns": {"mappingMode": "defineBelow", "value": {"done": True, "text": ""}},
        },
        720,
    )
    ack_row["alwaysOutputData"] = True
    ack_ok = _node(
        "Acknowledged",
        "n8n-nodes-base.code",
        2,
        {
            "mode": "runOnceForAllItems",
            "jsCode": "return [{json:{ok:true}}];",
        },
        960,
    )
    ack = _signed_webhook("Owner ack", "kothabot-owner-ack", [ack_check, ack_row, ack_ok])
    flow = _workflow(
        "KothaBot - owner inbox",
        [trigger, normalize, queue],
        {
            trigger["name"]: {"main": [[{"node": normalize["name"], "type": "main", "index": 0}]]},
            normalize["name"]: {"main": [[{"node": queue["name"], "type": "main", "index": 0}]]},
        },
    )
    for offset, part, prefix in [(600, poll, "Poll"), (1200, ack, "Ack")]:
        rename = {n["name"]: prefix + " - " + n["name"] for n in part["nodes"]}
        for n in part["nodes"]:
            n["name"] = rename[n["name"]]
            n["id"] = _id(n["name"])
            n["position"][1] += offset
            flow["nodes"].append(n)
        for src, links in part["connections"].items():
            flow["connections"][rename[src]] = {
                "main": [[{**c, "node": rename[c["node"]]} for c in links["main"][0]]]
            }
    flow["settings"].update(
        saveDataSuccessExecution="none", saveDataErrorExecution="none", saveManualExecutions=False
    )
    return flow


WORKFLOWS = {
    "owner-inbox.json": owner_inbox,
    "owner-reply.json": owner_reply,
    "order-alert.json": order_alert,
    "otp-email.json": otp_email,
    "summary-email.json": summary_email,
    "handoff-alert.json": handoff_alert,
    "approval-email.json": approval_email,
    "order-decision-email.json": order_decision_email,
    "keep-alive.json": keep_alive,
}

ROW_HEIGHT = 420

# (label, builder, what the sticky note above the row says)
SECTIONS = [
    (
        "Owner reply",
        owner_reply,
        "## Owner command replies (Telegram)\n"
        "Replies go only to the configured owner Chat ID. Same signed-event verifier and "
        "Telegram credential as order notifications. Do not enable execution-data saving.",
    ),
    (
        "Orders",
        order_alert,
        "## New orders (Telegram)\n"
        "Backend queues `order.placed` atomically with checkout.\n\n"
        "**Setup:** shared secret, owner Chat ID and Telegram credential. Customer details "
        "are enriched at delivery; execution data saving must stay disabled.",
    ),
    (
        "Handoff",
        handoff_alert,
        "## 1. Handoff alert (Telegram)\n"
        "Backend sends `handoff.created` the moment the agent opens a handoff ticket.\n\n"
        "**Setup:** secret in *Verify signature*; Telegram credential + Chat ID in "
        "*Telegram alert*.",
    ),
    (
        "Summary",
        summary_email,
        "## 2. Summary email (to the customer)\n"
        "Backend sends `conversation.summary` after a conversation ends "
        "(verified customers only).\n\n"
        "**Setup:** secret in *Verify signature*; SMTP credential + sender address in "
        "*Send summary email*.",
    ),
    (
        "OTP",
        otp_email,
        "## 3. OTP email (verification code)\n"
        "Backend sends `otp.requested` while the customer waits for the code. Never queued.\n\n"
        "**Setup:** secret in *Verify signature*; SMTP credential + sender address in "
        "*Send code email*.",
    ),
    (
        "Approval",
        approval_email,
        "## 4. Approval decision email (to the customer)\n"
        "Backend sends `approval.decided` when an admin approves or rejects a refund or "
        "discount request.\n\n"
        "**Setup:** secret in *Verify signature*; SMTP credential + sender address in "
        "*Send decision email*.",
    ),
    (
        "Order decision",
        order_decision_email,
        "## Order confirmed / rejected email (to the customer)\n"
        "Backend sends `order.decided` when the owner confirms or rejects a pending COD order "
        "from Telegram. The customer email is added at delivery, never queued.\n\n"
        "**Setup:** secret in *Verify signature*; SMTP credential + sender address in "
        "*Send order decision email*.",
    ),
    (
        "Keep-alive",
        keep_alive,
        "## 5. Keep-alive (OFF for now)\n"
        "Pings the backend `/health` every 10 minutes so the free server and Supabase stay "
        "awake.\n\n"
        "**Setup:** after the backend is deployed, put its URL in *GET /health*, then select "
        "both nodes and press `D` to enable them.",
    ),
]

README_NOTE = (
    "## KothaBot: all n8n workflows in one\n"
    "n8n only receives signed events from the backend; it never reads the database.\n\n"
    "1. Same secret as the backend's `N8N_WEBHOOK_SECRET` in the four *Verify signature* "
    "nodes (replace `PASTE_N8N_WEBHOOK_SECRET_HERE`).\n"
    "2. Credentials: Telegram (section 1), SMTP (sections 2, 3 and 4).\n"
    "3. Save, then switch the workflow to **Active**.\n\n"
    "Generated by n8n/build_workflows.py; do not edit by hand."
)


def _sticky(name: str, content: str, y: int, height: int = 190) -> dict:
    params = {"content": content, "width": 1100, "height": height, "color": 4}
    node = _node(name, "n8n-nodes-base.stickyNote", 1, params, -80)
    node["position"] = [-80, y]
    return node


def combined() -> dict:
    """The four workflows on one canvas, each row under a sticky note saying what it is. Node
    names get a section prefix so they stay unique; the keep-alive row ships disabled."""
    nodes: list[dict] = [_sticky("Read me", README_NOTE, -520, height=260)]
    connections: dict = {}
    for row, (label, build, note) in enumerate(SECTIONS):
        flow = build()
        top = row * ROW_HEIGHT - 200
        nodes.append(_sticky(f"{label} - note", note, top))
        rename = {n["name"]: f"{label} - {n['name']}" for n in flow["nodes"]}
        for node in flow["nodes"]:
            node = {**node, "name": rename[node["name"]]}
            node["id"] = _id(node["name"])
            node["position"] = [node["position"][0], top + 260]
            if label == "Keep-alive":
                node["disabled"] = True
            nodes.append(node)
        for src, link in flow["connections"].items():
            connections[rename[src]] = {
                "main": [[{**c, "node": rename[c["node"]]} for c in link["main"][0]]]
            }
    flow = _workflow("KothaBot - all workflows", nodes, connections)
    flow["settings"].update(
        saveDataSuccessExecution="none", saveDataErrorExecution="none", saveManualExecutions=False
    )
    return flow


def render() -> dict[str, str]:
    files = {name: build() for name, build in WORKFLOWS.items()}
    files["kothabot-all.json"] = combined()
    return {
        name: json.dumps(flow, indent=2, ensure_ascii=False) + "\n" for name, flow in files.items()
    }


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name, text in render().items():
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
        print("wrote", OUT / name)
