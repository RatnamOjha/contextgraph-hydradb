"""Read-only, explicitly labelled demo catalogs for the product Playground.

These definitions exercise the same generic retrieval functions used by the SDK.
Business catalogs are synthetic examples; Developer Tools uses a pinned MCP metadata
snapshot and does not launch or execute MCP servers.
"""
from __future__ import annotations

from copy import deepcopy
import json
import math
from pathlib import Path
from typing import Any


def _tool(key: str, name: str, description: str, server: str, **kwargs: Any) -> dict[str, Any]:
    return {"key": key, "name": name, "description": description, "server": server,
        "catalog": "", "provenance": "demo_catalog_fixture",
        "input_schema": {"type": "object", "properties": {}}, **kwargs}


_CATALOGS: dict[str, dict[str, Any]] = {
    "ecommerce-intelligence": {
        "label": "E-commerce Intelligence", "version": "synthetic-demo-v1",
        "source": "Synthetic business capability demo; not connected to a store or live data.",
        "demo": True, "examples": ["Investigate why sales dropped last week.", "Check inventory risk for the top selling products."],
        "tools": [
            _tool("ecommerce-intelligence.sales.get_revenue", "get_revenue", "Retrieve daily and weekly sales revenue for a store and date range.", "sales-analytics"),
            _tool("ecommerce-intelligence.sales.compare_periods", "compare_periods", "Compare sales revenue and order counts across two time periods.", "sales-analytics"),
            _tool("ecommerce-intelligence.inventory.get_stock", "get_stock", "Retrieve current inventory quantities and low stock levels by product.", "inventory"),
            _tool("ecommerce-intelligence.inventory.get_product", "get_product", "Look up product attributes, price, category, and stock keeping unit.", "inventory"),
            _tool("ecommerce-intelligence.ads.get_campaign_metrics", "get_campaign_metrics", "Retrieve advertising spend, clicks, conversions, and return on ad spend.", "advertising"),
            _tool("ecommerce-intelligence.ads.list_campaigns", "list_campaigns", "List advertising campaigns and their current state.", "advertising"),
            _tool("ecommerce-intelligence.orders.get_order", "get_order", "Retrieve an order, its status, line items, and customer reference.", "orders"),
            _tool("ecommerce-intelligence.store.get_store_summary", "get_store_summary", "Summarize store performance across sales, inventory, and advertising.", "store-analytics"),
        ], "dependencies": [], "conditional_dependencies": [],
    },
    "customer-support": {
        "label": "Customer Support", "version": "synthetic-demo-v1",
        "source": "Synthetic business capability demo; not connected to customer records or a live CRM.",
        "demo": True, "examples": ["Check whether this customer's order qualifies for a refund.", "Find the latest open support ticket for a customer."],
        "tools": [
            _tool("customer-support.customers.lookup_customer", "lookup_customer", "Find a customer profile by customer ID, email, or phone.", "crm"),
            _tool("customer-support.orders.list_orders", "list_orders", "List orders associated with a customer profile.", "orders"),
            _tool("customer-support.orders.get_order", "get_order", "Retrieve order status, totals, and fulfillment details by order ID.", "orders"),
            _tool("customer-support.tickets.search_tickets", "search_tickets", "Search support tickets by customer, status, or issue description.", "ticketing"),
            _tool("customer-support.tickets.get_ticket", "get_ticket", "Retrieve a support ticket conversation, status, and resolution history.", "ticketing"),
            _tool("customer-support.payments.get_payment", "get_payment", "Retrieve payment method, amount, and installment details for an order.", "payments"),
            _tool("customer-support.refunds.check_eligibility", "check_eligibility", "Check refund policy eligibility for an order and its return state.", "refund-policy"),
            _tool("customer-support.refunds.get_refund", "get_refund", "Retrieve refund status and amount for an order.", "refunds"),
        ],
        "dependencies": [["customer-support.refunds.check_eligibility", "customer-support.orders.get_order"]],
        "conditional_dependencies": [],
    },
}


def _catalogs() -> dict[str, dict[str, Any]]:
    """Load the actual pinned MCP tools/list snapshot for Developer Tools."""
    catalogs = deepcopy(_CATALOGS)
    fixture = Path(__file__).resolve().parent / "data" / "demo-catalogs" / "developer-tools.json"
    catalogs["developer-tools"] = json.loads(fixture.read_text())
    return catalogs


def estimate_tool_context_tokens(tools: list[dict[str, Any]]) -> int:
    """Consistent size estimate: compact canonical JSON UTF-8 bytes divided by four."""
    serialized = json.dumps(tools, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return math.ceil(len(serialized.encode("utf-8")) / 4)


def demo_catalogs() -> list[dict[str, Any]]:
    """Return catalog summaries and their tool metadata without shared graph writes."""
    result = []
    definitions = _catalogs()
    for key in ("developer-tools", "ecommerce-intelligence", "customer-support"):
        value = definitions[key]
        row = deepcopy(value)
        tools = row.pop("tools")
        row.update({"id": key, "tool_count": len(tools), "tools": tools,
            "estimated_tool_context_tokens": estimate_tool_context_tokens(tools)})
        result.append(row)
    return result


def get_demo_catalog(catalog: str) -> dict[str, Any] | None:
    value = _catalogs().get(catalog)
    if value is None:
        return None
    return {"id": catalog, **deepcopy(value)}
