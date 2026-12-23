# Billcrest API 4.2.0 release notes

Sample data. The same draft after a person fixed what the checker found.

## Breaking changes
- Invoice objects now return `account_id` where they used to return `customer_id`. To migrate, search your code for `customer_id` and replace it with `account_id` before upgrading.

## New
- Batch invoices: send up to 500 line items in one request to `POST /v4/invoices/batch`.
- Safe retries: every POST endpoint now accepts an `Idempotency-Key` header, so a retried request never creates a duplicate invoice.

## Fixes
- Webhooks no longer send twice when your endpoint answers with a 502.
- The Python SDK's `Client.list_invoices` no longer skips the last page of results.

## Deprecations
- `GET /v3/reports` will be removed in 5.0.0. (#810)

## Try it

```bash
pip install billcrest==4.2.0
```

```python
import os
from billcrest import Client

client = Client(api_key=os.environ["BILLCREST_KEY"])
batch = client.invoices.create_batch(account_id="acct_123", lines=lines)
```

```json
{"account_id": "acct_123", "lines": [{"sku": "plan-pro", "qty": 2}]}
```
