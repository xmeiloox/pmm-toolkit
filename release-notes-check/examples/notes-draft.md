# Billcrest API 4.2.0 release notes

Sample data. This draft has eight planted problems for the checker to find.

## New
- Batch invoices: send up to 500 line items in one request to `POST /v4/invoices/batch`.
- Safe retries: every POST endpoint now accepts an `Idempotency-Key` header, so a retried request never creates a duplicate invoice.
- Instant payouts to debit cards are now available in all regions.

## Changes
- Invoice objects now return `account_id` where they used to return `customer_id`.

## Fixes
- Webhooks no longer send twice when your endpoint answers with a 502.

## Try it

```bash
pip install billcrest==4.1.3
```

```python
import os
from billcrest import Client

client = Client(api_key=os.environ["BILLCREST_KEY"]
batch = client.invoices.create_batch(account_id="acct_123", lines=lines)
```

```json
{"account_id": "acct_123", "lines": [{"sku": "plan-pro", "qty": 2},]}
```
