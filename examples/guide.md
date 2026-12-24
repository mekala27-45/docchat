# Harbor Orders guide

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
