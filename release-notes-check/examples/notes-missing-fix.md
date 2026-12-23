# Billcrest API 4.2.0 release notes

Sample data. Clean except that one shipped fix and the deprecation are left out.

## Breaking changes
- Invoice objects now return `account_id` where they used to return `customer_id`. Update your integration: replace `customer_id` with `account_id` before upgrading.

## New
- Batch invoices: send up to 500 line items in one request to `POST /v4/invoices/batch`. (#812)
- Every POST endpoint accepts an `Idempotency-Key` header. (#815)

## Fixes
- Webhooks no longer send twice when your endpoint answers with a 502. (#799)
