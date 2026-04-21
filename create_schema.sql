CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ================================================================
-- 1. Users Table (Mutable Profile)
-- ================================================================
CREATE TABLE users (
    id              SERIAL PRIMARY KEY,
    guid            UUID                        NOT NULL DEFAULT gen_random_uuid(),
    last_name       VARCHAR(100)                NOT NULL,
    first_name      VARCHAR(100)                NOT NULL,
    email_address   VARCHAR(255) UNIQUE         NOT NULL,
    active          BOOLEAN                     NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMP WITH TIME ZONE    DEFAULT NOW(),
    updated_at      TIMESTAMP WITH TIME ZONE    DEFAULT NOW()
);

-- ================================================================
-- 2. Transactions Table (Immutable Ledger)
-- ================================================================
CREATE TABLE transactions (
    id                    SERIAL PRIMARY KEY,

    -- guid identifies the entire chain: all transactions in the same chain share the same value.
    -- Set on ORDER_CREATED (auto-generated or caller-provided), inherited by all child transactions.
    guid                  UUID                        NOT NULL,

    parent_transaction_id INT                         REFERENCES transactions(id),

    -- idempotency_key is unique per transaction and is the public reference to a specific transaction.
    -- Callers use it to reference a parent when creating a child transaction.
    idempotency_key       VARCHAR(255)                NOT NULL UNIQUE,

    user_id               INT                         NOT NULL REFERENCES users(id),

    -- Real-world timing: can be set manually for historical imports, defaults to NOW() for live transactions
    created_at            TIMESTAMP WITH TIME ZONE    NOT NULL DEFAULT NOW(),

    amount                NUMERIC(15, 2)              NOT NULL,
    currency              CHAR(3)                     NOT NULL,
    fx_rate               NUMERIC(18, 6)              NOT NULL DEFAULT 1.0,

    -- entry_type is NULL for operational states that do not move money (ORDER_CREATED, AUTHORIZATION,
    -- CAPTURE, VOID, DECLINED). Only SETTLEMENT (CREDIT), REFUND (DEBIT), and CHARGEBACK (DEBIT)
    -- carry an entry_type and affect the merchant balance.
    entry_type            VARCHAR(10)                 NULL,

    transaction_type      VARCHAR(50)                 NOT NULL,

    CONSTRAINT chk_entry_type CHECK (
        entry_type IS NULL OR entry_type IN ('DEBIT', 'CREDIT')
    ),
    CONSTRAINT chk_transaction_type CHECK (transaction_type IN (
        'ORDER_CREATED',  -- Customer intent, no money movement
        'AUTHORIZATION',  -- Funds reserved by the bank, no money movement
        'CAPTURE',        -- Merchant confirms the sale, no money movement yet
        'SETTLEMENT',     -- Cash actually received in the merchant bank account (CREDIT)
        'VOID',           -- Authorization cancelled before capture, no money movement
        'REFUND',         -- Money returned to the customer after capture (DEBIT)
        'CHARGEBACK',     -- Bank forcibly withdraws funds from the merchant (DEBIT)
        'DECLINED'        -- Bank refused the authorization, no money movement
    ))
);

-- ================================================================
-- 3. Indexes
-- ================================================================

-- guid is not unique (shared across a chain) but heavily queried to fetch full chains
CREATE INDEX        idx_transactions_guid        ON transactions (guid);
CREATE INDEX        idx_transactions_user_id     ON transactions (user_id);
CREATE INDEX        idx_transactions_parent_id   ON transactions (parent_transaction_id);

-- idempotency_key is unique per transaction — enforced at DB level
CREATE UNIQUE INDEX idx_transactions_idempotency ON transactions (idempotency_key);
CREATE UNIQUE INDEX idx_users_guid               ON users (guid);

-- ================================================================
-- 4. Trigger: automatically update users.updated_at on every UPDATE
-- ================================================================
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE 'plpgsql';

CREATE TRIGGER update_user_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW
    EXECUTE PROCEDURE update_updated_at_column();