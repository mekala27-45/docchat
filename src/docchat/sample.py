from __future__ import annotations

import copy

_ERROR = {
    "type": "object",
    "properties": {
        "code": {"type": "string", "description": "Machine readable error code"},
        "message": {"type": "string", "description": "Human readable explanation"},
        "request_id": {"type": "string", "description": "Correlation id for support"},
    },
    "required": ["code", "message"],
}

_ORDER = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "format": "uuid", "description": "Order identifier"},
        "status": {"type": "string", "enum": ["pending", "paid", "shipped", "cancelled"]},
        "total_cents": {"type": "integer", "description": "Order total in cents"},
        "currency": {"type": "string", "example": "USD"},
        "created_at": {"type": "string", "format": "date-time"},
    },
    "required": ["id", "status", "total_cents", "currency"],
}


def sample_spec(version="1.0.0"):
    spec = {
        "openapi": "3.1.0",
        "info": {
            "title": "Harbor Orders API",
            "version": version,
            "description": "Orders, customers, and fulfilment for the Harbor storefront. "
                           "All amounts are integer cents. Timestamps are UTC.",
        },
        "servers": [{"url": "https://api.harbor.example.com/v1"}],
        "security": [{"bearerAuth": []}],
        "components": {
            "securitySchemes": {
                "bearerAuth": {
                    "type": "http", "scheme": "bearer", "bearerFormat": "JWT",
                    "description": "Send a bearer token in the Authorization header. "
                                   "Tokens expire after one hour.",
                },
                "apiKeyAuth": {
                    "type": "apiKey", "in": "header", "name": "X-Api-Key",
                    "description": "Partner key for administrative operations.",
                },
            },
            "schemas": {"Error": copy.deepcopy(_ERROR), "Order": copy.deepcopy(_ORDER)},
        },
        "paths": {
            "/orders": {
                "get": {
                    "operationId": "listOrders", "summary": "List orders",
                    "description": "Returns orders newest first, filtered by status when given.",
                    "tags": ["orders"],
                    "parameters": [
                        {"name": "status", "in": "query", "required": False,
                         "description": "Filter by order status",
                         "schema": {"type": "string",
                                    "enum": ["pending", "paid", "shipped", "cancelled"]}},
                        {"name": "limit", "in": "query", "required": False,
                         "description": "Page size, at most 100",
                         "schema": {"type": "integer", "default": 25, "example": 10}},
                    ],
                    "responses": {
                        "200": {"description": "A page of orders",
                                "content": {"application/json": {"schema": {
                                    "type": "object",
                                    "properties": {
                                        "orders": {"type": "array", "items": {"$ref": "#/components/schemas/Order"}},
                                        "next_cursor": {"type": "string"},
                                    },
                                    "required": ["orders"]}}}},
                        "401": {"description": "Missing or expired token",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
                        "429": {"description": "Rate limit exceeded, retry after the window resets",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
                    },
                },
                "post": {
                    "operationId": "createOrder", "summary": "Create an order",
                    "description": "Creates an order for a customer with one or more line items.",
                    "tags": ["orders"],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "customer_id": {"type": "string", "format": "uuid",
                                                    "description": "Customer placing the order"},
                                    "items": {"type": "array", "description": "Line items",
                                              "items": {"type": "object", "properties": {
                                                  "sku": {"type": "string"},
                                                  "quantity": {"type": "integer"},
                                              }, "required": ["sku", "quantity"]}},
                                    "note": {"type": "string", "description": "Optional delivery note"},
                                },
                                "required": ["customer_id", "items"]},
                            "example": {"customer_id": "00000000-0000-4000-8000-000000000000",
                                        "items": [{"sku": "HB-100", "quantity": 2}]}}},
                    },
                    "responses": {
                        "201": {"description": "Order created",
                                "content": {"application/json": {
                                    "schema": {"$ref": "#/components/schemas/Order"},
                                    "example": {"id": "ord_123", "status": "pending",
                                                "total_cents": 4200, "currency": "USD"}}}},
                        "400": {"description": "Validation failed, the error code names the field",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
                        "401": {"description": "Missing or expired token",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
                    },
                },
            },
            "/orders/{order_id}": {
                "parameters": [
                    {"name": "order_id", "in": "path", "required": True,
                     "description": "Order identifier",
                     "schema": {"type": "string", "example": "ord_123"}},
                ],
                "get": {
                    "operationId": "getOrder", "summary": "Get one order",
                    "description": "Returns a single order by identifier.",
                    "tags": ["orders"],
                    "responses": {
                        "200": {"description": "The order",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Order"}}}},
                        "404": {"description": "No order with that identifier",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
                    },
                },
                "delete": {
                    "operationId": "deleteOrder", "summary": "Delete a draft order",
                    "description": "Deletes a draft order that was never paid.",
                    "tags": ["orders"],
                    "responses": {
                        "204": {"description": "Order deleted"},
                        "409": {"description": "Only draft orders can be deleted",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
                    },
                },
            },
            "/orders/{order_id}/cancel": {
                "post": {
                    "operationId": "cancelOrder", "summary": "Cancel an order",
                    "description": "Cancels a pending or paid order and starts the refund.",
                    "tags": ["orders"],
                    "parameters": [
                        {"name": "order_id", "in": "path", "required": True,
                         "schema": {"type": "string", "example": "ord_123"}},
                    ],
                    "requestBody": {"content": {"application/json": {"schema": {
                        "type": "object",
                        "properties": {
                            "reason": {"type": "string", "description": "Why the order is cancelled"},
                            "notify_customer": {"type": "boolean", "default": True},
                        },
                        "required": ["reason"]}}}},
                    "responses": {
                        "200": {"description": "Order cancelled",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Order"}}}},
                        "404": {"description": "No order with that identifier",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
                        "409": {"description": "Shipped orders cannot be cancelled",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
                    },
                },
            },
            "/customers/{customer_id}": {
                "get": {
                    "operationId": "getCustomer", "summary": "Get one customer",
                    "description": "Returns a customer profile without payment details.",
                    "tags": ["customers"],
                    "parameters": [
                        {"name": "customer_id", "in": "path", "required": True,
                         "schema": {"type": "string", "format": "uuid"}},
                    ],
                    "responses": {
                        "200": {"description": "The customer",
                                "content": {"application/json": {"schema": {
                                    "type": "object",
                                    "properties": {
                                        "id": {"type": "string", "format": "uuid"},
                                        "email": {"type": "string", "format": "email"},
                                        "name": {"type": "string"},
                                    },
                                    "required": ["id", "email"]}}}},
                        "404": {"description": "No customer with that identifier",
                                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
                    },
                },
            },
        },
    }
    if version.startswith("2"):
        spec = copy.deepcopy(spec)
        del spec["paths"]["/orders/{order_id}"]["delete"]
        spec["paths"]["/orders/{order_id}/tracking"] = {
            "get": {
                "operationId": "getTracking", "summary": "Get shipment tracking",
                "description": "Returns carrier tracking events for a shipped order.",
                "tags": ["orders"],
                "parameters": [{"name": "order_id", "in": "path", "required": True,
                                "schema": {"type": "string", "example": "ord_123"}}],
                "responses": {"200": {"description": "Tracking events",
                                      "content": {"application/json": {"schema": {
                                          "type": "object",
                                          "properties": {"carrier": {"type": "string"},
                                                         "events": {"type": "array", "items": {"type": "string"}}},
                                          "required": ["carrier"]}}}}},
            },
        }
        create = spec["paths"]["/orders"]["post"]
        schema = create["requestBody"]["content"]["application/json"]["schema"]
        schema["properties"]["channel"] = {"type": "string", "enum": ["web", "mobile", "partner"]}
        schema["required"].append("channel")
        create["responses"]["409"] = {
            "description": "Duplicate order for the idempotency key",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}}
        listing = spec["paths"]["/orders"]["get"]
        listing["parameters"][0]["schema"]["enum"] = ["pending", "paid", "shipped"]
        listing["parameters"][1]["schema"]["type"] = "string"
        listing["parameters"].append(
            {"name": "expand", "in": "query", "required": False,
             "description": "Comma separated expansions", "schema": {"type": "string"}})
        order_schema = spec["components"]["schemas"]["Order"]
        del order_schema["properties"]["total_cents"]
        order_schema["required"].remove("total_cents")
        order_schema["properties"]["total"] = {"type": "object", "description": "Money total"}
        spec["paths"]["/customers/{customer_id}"]["get"]["deprecated"] = True
        spec["paths"]["/orders/{order_id}/cancel"]["post"]["security"] = [
            {"bearerAuth": []}, {"apiKeyAuth": []}]
    return spec


SAMPLE_GUIDE = """# Harbor Orders guide

## Getting started

Create a token in the dashboard, then send it on every request.
Example header from an old tutorial: Authorization: Bearer abcdef1234567890XYZtoken
Never commit a real token. Tokens expire after one hour, so refresh before
long batch jobs and retry once on a 401 response.

## Pagination

GET /orders returns orders newest first. Pass limit for the page size and
follow next_cursor until it is empty. The status filter accepts pending,
paid, shipped, and cancelled in version 1.

## Refunds and cancellation

POST /orders/{order_id}/cancel starts the refund for a pending or paid
order. Shipped orders return 409 and must go through the returns flow.
The refund lands on the original payment method within five business days.

## Rate limits

The API allows 600 requests per minute per token. A 429 response means the
window is exhausted; wait for the reset before retrying, and keep batch
jobs under the limit with a small delay between pages.
"""
