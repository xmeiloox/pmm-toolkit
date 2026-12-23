# Changelog

Sample data. Billcrest is a made-up invoicing API.

## 4.2.0 (3 weeks ago)
- added: #812 `POST /v4/invoices/batch` accepts up to 500 line items per request
- added: #815 `Idempotency-Key` header supported on all POST routes
- changed: BREAKING #807 rename `customer_id` to `account_id` on Invoice objects
- fixed: #799 webhook retry no longer double-sends on 502 from receiver
- fixed: #801 python SDK `Client.list_invoices` pagination skipped last page
- deprecated: #810 `GET /v3/reports` scheduled for removal in 5.0.0
- internal: #803 bump httpx 0.27 to 0.28
- internal: #805 refactor retry scheduler

## 4.1.3 (12 weeks ago)
- fixed: #790 currency rounding on JPY invoices
- internal: #788 move CI to new runners
