-- ================================================================
-- 0. Clean database and reset sequences
-- ================================================================
TRUNCATE users, transactions RESTART IDENTITY CASCADE;

-- ================================================================
-- 1. Users
-- ================================================================
INSERT INTO users (id, guid, last_name, first_name, email_address, active) VALUES
(1, '90cb76ea-fbb6-407b-8d95-4326d3458bba', 'Bruce', 'Wayne',  'bruce.wayne@imnotbatman.com', TRUE),
(2, '7b546299-313a-428a-9929-04bf1658c229', 'Tony',  'Stark',  'tony@starkindustries.com',    TRUE),
(3, '8415aeec-266c-4a93-bfb9-84eada4b2280', 'Diana', 'Prince', 'diana.prince@wonderful.com',  TRUE),
(4, '6cfdfda0-3221-414c-9e3a-035dbf12a5d8', 'Peter', 'Parker', 'pparker@spideysense.com',     FALSE);

-- ================================================================
-- 2. Bruce Wayne: complete happy path in EUR (fx_rate 1.0)
--    guid shared across the full chain: 550e8400-e29b-41d4-a716-446655440000
--    ORDER_CREATED → AUTHORIZATION → CAPTURE → SETTLEMENT
-- ================================================================

INSERT INTO transactions (id, guid, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (1, '550e8400-e29b-41d4-a716-446655440000', 1, 47.99, 'EUR', 1.0, NULL, 'ORDER_CREATED', '2026-02-01 09:55:00+00', '8b3684a0-7695-4674-954d-6e10086c5f7e');

INSERT INTO transactions (id, guid, parent_transaction_id, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (2, '550e8400-e29b-41d4-a716-446655440000', 1, 1, 47.99, 'EUR', 1.0, NULL, 'AUTHORIZATION', '2026-02-01 10:00:00+00', '26b21908-7278-43d7-bc0f-9029a23f461e');

INSERT INTO transactions (id, guid, parent_transaction_id, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (3, '550e8400-e29b-41d4-a716-446655440000', 2, 1, 47.99, 'EUR', 1.0, NULL, 'CAPTURE', '2026-02-01 14:00:00+00', 'f9e05417-66a9-467f-8386-896895a9856c');

-- Cash lands in merchant bank account (CREDIT: money received by the merchant)
INSERT INTO transactions (id, guid, parent_transaction_id, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (4, '550e8400-e29b-41d4-a716-446655440000', 3, 1, 47.99, 'EUR', 1.0, 'CREDIT', 'SETTLEMENT', '2026-02-03 09:00:00+00', '716a503a-67b1-456b-a249-165f6f4c718c');

-- ================================================================
-- 3. Tony Stark: USD transaction with partial refund (fx_rate 0.92)
--    guid shared across the full chain: a1b2c3d4-e5f6-47a8-b9c0-d1e2f3a4b5c6
--    ORDER_CREATED → AUTHORIZATION → CAPTURE → SETTLEMENT → REFUND
-- ================================================================

INSERT INTO transactions (id, guid, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (5, 'a1b2c3d4-e5f6-47a8-b9c0-d1e2f3a4b5c6', 2, 100.00, 'USD', 0.92, NULL, 'ORDER_CREATED', '2026-02-10 09:45:00+00', '58172dfb-90e6-4927-9c98-106429532824');

INSERT INTO transactions (id, guid, parent_transaction_id, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (6, 'a1b2c3d4-e5f6-47a8-b9c0-d1e2f3a4b5c6', 5, 2, 100.00, 'USD', 0.92, NULL, 'AUTHORIZATION', '2026-02-10 10:00:00+00', '48378943-41a4-4903-9118-2045e0503029');

INSERT INTO transactions (id, guid, parent_transaction_id, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (7, 'a1b2c3d4-e5f6-47a8-b9c0-d1e2f3a4b5c6', 6, 2, 100.00, 'USD', 0.92, NULL, 'CAPTURE', '2026-02-10 11:00:00+00', 'c679a957-9d7a-42c6-9400-01d016911f90');

-- Cash lands in merchant bank account (CREDIT: money received by the merchant)
INSERT INTO transactions (id, guid, parent_transaction_id, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (8, 'a1b2c3d4-e5f6-47a8-b9c0-d1e2f3a4b5c6', 7, 2, 100.00, 'USD', 0.92, 'CREDIT', 'SETTLEMENT', '2026-02-12 09:00:00+00', 'a6f5e9d4-1a2b-3c4d-5e6f-7a8b9c0d1e2f');

-- Partial refund of $20 using the original fx_rate (DEBIT: money leaving the merchant)
INSERT INTO transactions (id, guid, parent_transaction_id, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (9, 'a1b2c3d4-e5f6-47a8-b9c0-d1e2f3a4b5c6', 8, 2, 20.00, 'USD', 0.92, 'DEBIT', 'REFUND', '2026-02-15 15:00:00+00', 'e8b83921-6893-41c3-8f0a-37e4c5b62719');

-- ================================================================
-- 4. Diana Prince: cancellation before capture (fx_rate 0.91)
--    guid shared across the full chain: f47ac10b-58cc-4372-a567-0e02b2c3d479
--    ORDER_CREATED → AUTHORIZATION → VOID
-- ================================================================

INSERT INTO transactions (id, guid, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (10, 'f47ac10b-58cc-4372-a567-0e02b2c3d479', 3, 99.95, 'USD', 0.91, NULL, 'ORDER_CREATED', '2026-02-05 08:00:00+00', '1e523f6d-3f0b-482a-886d-375f48744186');

INSERT INTO transactions (id, guid, parent_transaction_id, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (11, 'f47ac10b-58cc-4372-a567-0e02b2c3d479', 10, 3, 99.95, 'USD', 0.91, NULL, 'AUTHORIZATION', '2026-02-05 08:01:00+00', 'a437190b-9372-4e67-9d0a-6f02b2c3d479');

-- Authorization released, no money moved (entry_type NULL)
INSERT INTO transactions (id, guid, parent_transaction_id, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (12, 'f47ac10b-58cc-4372-a567-0e02b2c3d479', 11, 3, 99.95, 'USD', 0.91, NULL, 'VOID', '2026-02-05 08:05:00+00', '394857b2-3948-4756-a938-4756b38475c2');

-- ================================================================
-- 5. Peter Parker: bank rejection (fx_rate 0.91)
--    guid shared across the full chain: d9b2f3e4-c5a6-4123-8901-b2c3d4e5f6a7
--    ORDER_CREATED → DECLINED
-- ================================================================

INSERT INTO transactions (id, guid, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (13, 'd9b2f3e4-c5a6-4123-8901-b2c3d4e5f6a7', 4, 75.00, 'USD', 0.91, NULL, 'ORDER_CREATED', '2026-02-06 11:59:00+00', '4a3b2c1d-0e9f-8a7b-6c5d-4e3f2a1b0c9d');

-- Bank declined — no money moved (entry_type NULL)
INSERT INTO transactions (id, guid, parent_transaction_id, user_id, amount, currency, fx_rate, entry_type, transaction_type, created_at, idempotency_key)
VALUES (14, 'd9b2f3e4-c5a6-4123-8901-b2c3d4e5f6a7', 13, 4, 75.00, 'USD', 0.91, NULL, 'DECLINED', '2026-02-06 12:00:00+00', 'b1a2c3d4-e5f6-7a8b-9c0d-e1f2a3b4c5d6');

-- ================================================================
-- 6. Reset sequences to avoid conflicts on future inserts
-- ================================================================
SELECT setval(pg_get_serial_sequence('users',        'id'), COALESCE(MAX(id), 1)) FROM users;
SELECT setval(pg_get_serial_sequence('transactions', 'id'), COALESCE(MAX(id), 1)) FROM transactions;