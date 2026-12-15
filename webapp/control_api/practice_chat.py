"""Practice-mode chat: each crew member answers with a standard summary of the real data.

No AI is used, so the answer doesn't follow the exact wording of the question. Every reply
says so. Switching to Live AI gives answers to the exact question.
"""
from __future__ import annotations

from tools import (
    inventory_tools,
    logistics_tools,
    production_tools,
    quality_tools,
    risk_tools,
    supplier_tools,
)

NOTE = ("_Practice mode: this is a standard summary from the factory data, not an AI answer "
        "to your exact question. Switch to Live AI in Settings for that._")


def _supplier() -> str:
    delayed = supplier_tools.find_delayed_purchase_orders.invoke({})["delayed"]
    lines = [f"**{len(delayed)} supplier order(s) are late.**"]
    for order in delayed:
        lines.append(f"- {order['id']} from {order['supplier_name']}: {order['qty']} "
                     f"{order['material_id']}, {int(order['days_late'])} days late")
    return "\n".join(lines)


def _inventory() -> str:
    steel = inventory_tools.check_stock_across_warehouses.invoke({"material_id": "M-STEEL"})
    low = inventory_tools.find_low_stock.invoke({})["low_stock"]
    expiring = inventory_tools.find_expiring_stock.invoke({"within_days": 14})["lots"]
    lines = ["**Steel sheet stock by warehouse:**"]
    lines += [f"- {w['city']}: {w['qty']}" for w in steel["warehouses"]]
    lines.append(f"\n**Low stock:** {len(low)} item(s)" + "".join(
        f"\n- {m['name']}: {m['total_stock']} of {m['reorder_point']}" for m in low))
    lines.append(f"\n**Expiring within 14 days:** {len(expiring)} lot(s)" + "".join(
        f"\n- {lot['material_name']} {lot['lot_code']}: {lot['qty']} on {lot['expiry_date']}"
        for lot in expiring))
    return "\n".join(lines)


def _production() -> str:
    orders = production_tools.check_production_schedule.invoke({})["orders"]
    lines = [f"**{len(orders)} production order(s) are open.**"]
    for order in orders:
        lines.append(f"- {order['id']} on {order['machine_name']} ({order['machine_status']}): "
                     f"{order['qty_done']} of {order['qty']} done, due {order['due_date']}")
    down = [o for o in orders if o["machine_status"] == "DOWN"]
    if down:
        lines.append(f"\n**Machines down:** {', '.join(o['machine_name'] for o in down)}")
    return "\n".join(lines)


def _logistics() -> str:
    shipments = logistics_tools.check_shipments.invoke({})["shipments"]
    at_risk = logistics_tools.find_customer_orders_at_risk.invoke(
        {"material_id": "M-STEEL"})["customer_orders"]
    lines = [f"**{len(shipments)} shipment(s) are on their way or planned.**"]
    for item in shipments:
        damage = f", {item['damaged_qty']} damaged" if item["damaged_qty"] else ""
        lines.append(f"- {item['id']} to {item['customer_name']}: {item['status'].lower()}, "
                     f"arriving {item['eta']}{damage}")
    lines.append(f"\n**Customer orders at risk from the steel shortage:** {len(at_risk)}")
    lines += [f"- {o['id']} for {o['customer_name']}, due {o['promised_date']}" for o in at_risk]
    return "\n".join(lines)


def _quality() -> str:
    results = quality_tools.check_quality_results.invoke({})
    checked = sum(o["checked"] for o in results["orders"])
    rejected = sum(o["rejected"] for o in results["orders"])
    lines = [f"**{checked - rejected} of {checked} inspected products passed "
             f"({rejected} rejected).**"]
    for order in results["orders"]:
        flag = " (above the limit)" if order["above_limit"] else ""
        lines.append(f"- {order['production_order_id']}: {order['checked'] - order['rejected']} "
                     f"passed, {order['rejected']} rejected, "
                     f"{round(order['reject_rate'] * 100)}% rejects{flag}")
    recurring = quality_tools.find_recurring_defects.invoke({})["recurring"]
    if recurring:
        lines.append("\n**Repeated defects:**")
        lines += [f"- {d['defect']} on {d['product_id']}: {d['inspections']} inspections"
                  for d in recurring]
    return "\n".join(lines)


def _risk() -> str:
    reviewed = risk_tools.review_recovery_options.invoke({})
    if not reviewed["disruption"]:
        return "**No supply problem is open right now.**"
    options = reviewed["options"]
    workable = [o for o in options if o["feasible"]]
    flagged = [o for o in options if o["risk_flags"]]
    lines = [f"**{len(options)} recovery options: {len(workable)} workable, "
             f"{len(options) - len(workable)} not workable, {len(flagged)} with risk warnings.**"]
    for option in options:
        status = "workable" if option["feasible"] else "not workable"
        warning = "; ".join(option["risk_flags"]) or "no warnings"
        lines.append(f"- {option['label']} ({status}): {warning}")
    return "\n".join(lines)


def _manager() -> str:
    return "\n\n".join(["Here's the overall picture.", _supplier(), _risk()])


ANSWERS = {"manager": _manager, "supplier": _supplier, "inventory": _inventory,
           "production": _production, "logistics": _logistics, "quality": _quality,
           "risk": _risk}


def practice_answer(member: str, attachment: dict | None = None) -> dict:
    parts = [ANSWERS[member]()]
    if attachment:
        lines = [line for line in attachment["text"].splitlines() if line.strip()]
        parts.append(f"I received **{attachment['name']}** ({len(lines)} non-empty lines). "
                     "In Live AI mode I can read and use it in my answer.")
    parts.append(NOTE)
    return {"reply": "\n\n".join(parts), "tool_calls": []}
