from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy import create_engine, Column, Integer, String, Boolean, Numeric, DateTime, ForeignKey, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import sessionmaker, Session, relationship, declarative_base
from pydantic import BaseModel, EmailStr, ConfigDict
from typing import Optional
from datetime import datetime
from decimal import Decimal
import uuid

# ---------------------------------------------------------------
# 1. Database connection
#    Reads DATABASE_URL from the environment so it can be configured
#    via Docker / docker-compose without changing the code.
# ---------------------------------------------------------------
import os

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is not set")

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# ---------------------------------------------------------------
# 2. Constants — valid transaction types and their rules
# ---------------------------------------------------------------
VALID_TRANSACTION_TYPES = {
    "ORDER_CREATED",
    "AUTHORIZATION",
    "CAPTURE",
    "SETTLEMENT",
    "VOID",
    "REFUND",
    "CHARGEBACK",
    "DECLINED",
}

# For each transaction_type, defines:
#   - requires_parent      : whether a parent_idempotency_key is mandatory
#   - required_parent_type : the transaction_type the parent must have
#   - entry_type           : CREDIT / DEBIT / None
#                            None   = operational state, no money moved
#                            CREDIT = money received by the merchant
#                            DEBIT  = money leaving the merchant
TRANSACTION_RULES = {
    "ORDER_CREATED": {"requires_parent": False, "required_parent_type": None,            "entry_type": None},
    "AUTHORIZATION": {"requires_parent": True,  "required_parent_type": "ORDER_CREATED", "entry_type": None},
    "CAPTURE":       {"requires_parent": True,  "required_parent_type": "AUTHORIZATION", "entry_type": None},
    "SETTLEMENT":    {"requires_parent": True,  "required_parent_type": "CAPTURE",       "entry_type": "CREDIT"},
    "VOID":          {"requires_parent": True,  "required_parent_type": "AUTHORIZATION", "entry_type": None},
    "REFUND":        {"requires_parent": True,  "required_parent_type": "SETTLEMENT",    "entry_type": "DEBIT"},
    "CHARGEBACK":    {"requires_parent": True,  "required_parent_type": "SETTLEMENT",    "entry_type": "DEBIT"},
    "DECLINED":      {"requires_parent": True,  "required_parent_type": "ORDER_CREATED", "entry_type": None},
}

# Types that can only appear once per parent
UNIQUE_IN_CHAIN = {"AUTHORIZATION", "CAPTURE", "SETTLEMENT", "VOID", "DECLINED"}


# ---------------------------------------------------------------
# 3. SQLAlchemy ORM models
# ---------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id            = Column(Integer, primary_key=True, index=True)
    guid          = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4)
    last_name     = Column(String(100), nullable=False)
    first_name    = Column(String(100), nullable=False)
    email_address = Column(String(255), unique=True, nullable=False)
    active        = Column(Boolean, nullable=False, default=True)
    created_at    = Column(DateTime(timezone=True), server_default=text("NOW()"))
    updated_at    = Column(DateTime(timezone=True), server_default=text("NOW()"))

    transactions  = relationship("Transaction", back_populates="user")


class Transaction(Base):
    __tablename__ = "transactions"

    id                    = Column(Integer, primary_key=True, index=True)

    # guid identifies the entire chain — all transactions in the same chain share the same guid.
    # It is set on ORDER_CREATED (auto-generated or caller-provided) and inherited by all children.
    guid                  = Column(UUID(as_uuid=True), nullable=False, index=True)

    parent_transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=True)

    # idempotency_key is unique per transaction and is used for deduplication.
    # Callers can provide it to safely retry requests; if omitted it is auto-generated.
    idempotency_key       = Column(String(255), unique=True, nullable=False)

    user_id               = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at            = Column(DateTime(timezone=True), nullable=False, server_default=text("NOW()"))
    amount                = Column(Numeric(15, 2), nullable=False)
    currency              = Column(String(3), nullable=False)
    fx_rate               = Column(Numeric(18, 6), nullable=False, default=1.0)
    entry_type            = Column(String(10), nullable=True)   # NULL for non-accounting transactions
    transaction_type      = Column(String(50), nullable=False)

    user   = relationship("User", back_populates="transactions")
    parent = relationship(
        "Transaction",
        remote_side="Transaction.id",
        foreign_keys=[parent_transaction_id],
        backref="children"
    )


# ---------------------------------------------------------------
# 4. Pydantic schemas
# ---------------------------------------------------------------

# --- Users ---
class UserCreate(BaseModel):
    last_name:     str
    first_name:    str
    email_address: EmailStr
    active:        bool = True

class UserUpdate(BaseModel):
    last_name:     Optional[str]      = None
    first_name:    Optional[str]      = None
    email_address: Optional[EmailStr] = None
    active:        Optional[bool]     = None

class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    guid:          uuid.UUID
    last_name:     str
    first_name:    str
    email_address: str
    active:        bool
    created_at:    datetime
    updated_at:    datetime

# --- Transactions ---
class TransactionCreate(BaseModel):
    transaction_type:  str
    # For child transactions: the shared guid of the chain (same value on every transaction in the chain)
    transaction_guid:  Optional[uuid.UUID] = None
    idempotency_key:   Optional[str]       = None  # Auto-generated UUID if not provided
    # ORDER_CREATED only — all fields below are inherited from the chain for child transactions
    guid:              Optional[uuid.UUID] = None  # Chain guid — auto-generated if not provided; must be unique
    user_guid:         Optional[uuid.UUID] = None
    amount:            Optional[Decimal]   = None  # Optional for REFUND/CHARGEBACK — defaults to remaining balance
    currency:          Optional[str]       = None
    fx_rate:           Optional[Decimal]   = None  # Defaults to 1.0 if not provided

class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    guid:             uuid.UUID   # Shared across the entire chain — use this to reference the chain
    idempotency_key:  str         # Unique per transaction — used for deduplication only
    user_guid:        Optional[uuid.UUID] = None
    created_at:       datetime
    amount:           Decimal
    currency:         str
    fx_rate:          Decimal
    entry_type:       Optional[str]  # None for non-accounting transaction types
    transaction_type: str

# --- Balance ---
class CurrencyBalance(BaseModel):
    currency: str
    balance:  Decimal

class UserBalanceResponse(BaseModel):
    user_guid: uuid.UUID
    balances:  list[CurrencyBalance]


# ---------------------------------------------------------------
# 5. App initialization
# ---------------------------------------------------------------
app = FastAPI(title="Fintech Ledger API")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


# ---------------------------------------------------------------
# 6. Transaction validation helpers
# ---------------------------------------------------------------

def get_children_of_type(db: Session, parent_id: int, transaction_type: str) -> list:
    """Return all children of a parent that match a given transaction_type."""
    return db.query(Transaction).filter(
        Transaction.parent_transaction_id == parent_id,
        Transaction.transaction_type == transaction_type
    ).all()


def validate_and_build_transaction(payload: TransactionCreate, db: Session) -> dict:
    """
    Central validation function. Enforces all business rules and returns
    a fully resolved dict ready to be inserted into the database.
    - For ORDER_CREATED: all fields provided explicitly by the caller
    - For child transactions: transaction_guid identifies the chain; the API automatically
      locates the correct parent by type, validates chain rules, and inherits all fields
    - entry_type is derived automatically (CREDIT, DEBIT, or None)
    - idempotency_key is auto-generated if not provided
    """
    t_type = payload.transaction_type.upper()

    # 1. Valid transaction_type
    if t_type not in VALID_TRANSACTION_TYPES:
        raise HTTPException(status_code=422, detail=f"Invalid transaction_type: {t_type}")

    rules = TRANSACTION_RULES[t_type]

    # 2. Parent requirement
    if rules["requires_parent"] and not payload.transaction_guid:
        raise HTTPException(status_code=422, detail=f"{t_type} requires a transaction_guid")
    if not rules["requires_parent"] and payload.transaction_guid:
        raise HTTPException(status_code=422, detail=f"{t_type} must not have a transaction_guid")

    # ---------------------------------------------------------------
    # ORDER_CREATED: all fields must be explicitly provided
    # ---------------------------------------------------------------
    if t_type == "ORDER_CREATED":
        if not payload.user_guid:
            raise HTTPException(status_code=422, detail="ORDER_CREATED requires user_guid")
        if payload.amount is None:
            raise HTTPException(status_code=422, detail="ORDER_CREATED requires amount")
        if not payload.currency:
            raise HTTPException(status_code=422, detail="ORDER_CREATED requires currency")
        if payload.amount <= 0:
            raise HTTPException(status_code=422, detail="Amount must be positive")
        if len(payload.currency) != 3:
            raise HTTPException(status_code=422, detail="Currency must be a 3-letter ISO 4217 code")
        if payload.currency.upper() == "EUR" and payload.fx_rate is not None and payload.fx_rate != 1:
            raise HTTPException(status_code=422, detail="fx_rate must be 1.0 for EUR transactions")

        # Resolve user_guid → internal user
        user = db.query(User).filter(User.guid == payload.user_guid).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        if not user.active:
            raise HTTPException(status_code=403, detail="Cannot create a transaction for a disabled user")

        # Chain guid: use caller-provided value if given, otherwise auto-generate
        if payload.guid is not None:
            existing = db.query(Transaction).filter(Transaction.guid == payload.guid).first()
            if existing:
                raise HTTPException(status_code=409, detail="Provided guid is already in use")
            chain_guid = payload.guid
        else:
            chain_guid = uuid.uuid4()

        return {
            "transaction_type": t_type,
            "entry_type":       rules["entry_type"],
            "guid":             chain_guid,
            "user_id":          user.id,
            "amount":           payload.amount,
            "currency":         payload.currency.upper(),
            "fx_rate":          Decimal("1.0") if payload.currency.upper() == "EUR" else (payload.fx_rate if payload.fx_rate is not None else Decimal("1.0")),
            "idempotency_key":  payload.idempotency_key or str(uuid.uuid4()),
        }

    # ---------------------------------------------------------------
    # Child transactions: find the correct parent by type within the chain
    # ---------------------------------------------------------------

    # Fetch all transactions in the chain
    chain = db.query(Transaction).filter(
        Transaction.guid == payload.transaction_guid
    ).all()

    if not chain:
        raise HTTPException(status_code=404, detail="No transactions found for this transaction_guid")

    # Check the user linked to this chain is still active
    user = db.query(User).filter(User.id == chain[0].user_id).first()
    if not user.active:
        raise HTTPException(status_code=403, detail="Cannot create a transaction for a disabled user")

    # Terminal: VOID and DECLINED close the chain — no further transactions allowed
    if any(t.transaction_type in ("VOID", "DECLINED") for t in chain):
        raise HTTPException(status_code=409, detail="Chain is closed: VOID or DECLINED already recorded")

    # Locate the expected parent within the chain
    required_parent_type = rules["required_parent_type"]
    parent = next((t for t in chain if t.transaction_type == required_parent_type), None)
    if not parent:
        raise HTTPException(
            status_code=422,
            detail=f"{t_type} requires a {required_parent_type} in the chain, none found"
        )

    # Types that can only appear once per chain
    if t_type in UNIQUE_IN_CHAIN:
        already_exists = any(t.transaction_type == t_type for t in chain)
        if already_exists:
            raise HTTPException(
                status_code=409,
                detail=f"A {t_type} already exists in this chain"
            )

    # VOID: chain must not already contain a CAPTURE
    if t_type == "VOID":
        if any(t.transaction_type == "CAPTURE" for t in chain):
            raise HTTPException(
                status_code=409,
                detail="Cannot VOID: the chain already has a CAPTURE"
            )

    # REFUND and CHARGEBACK are mutually exclusive on the same chain
    if t_type == "REFUND" and any(t.transaction_type == "CHARGEBACK" for t in chain):
        raise HTTPException(status_code=409, detail="Cannot add REFUND: chain already has a CHARGEBACK")
    if t_type == "CHARGEBACK" and any(t.transaction_type == "REFUND" for t in chain):
        raise HTTPException(status_code=409, detail="Cannot add CHARGEBACK: chain already has a REFUND")

    # REFUND: optional amount — defaults to remaining refundable balance (capped at SETTLEMENT amount)
    if t_type == "REFUND":
        existing_refunds = [t for t in chain if t.transaction_type == "REFUND"]
        total_refunded   = sum(r.amount for r in existing_refunds)
        remaining        = parent.amount - total_refunded
        if remaining <= 0:
            raise HTTPException(status_code=409, detail="Already fully refunded")
        if payload.amount is None:
            resolved_amount = remaining
        else:
            if payload.amount <= 0:
                raise HTTPException(status_code=422, detail="Refund amount must be positive")
            if payload.amount > remaining:
                raise HTTPException(
                    status_code=422,
                    detail=f"Refund amount exceeds the remaining refundable balance. "
                           f"Already refunded: {total_refunded}, "
                           f"Original settlement: {parent.amount}, "
                           f"Maximum remaining refund allowed: {remaining}"
                )
            resolved_amount = payload.amount

    # CHARGEBACK: optional amount — defaults to remaining chargebackable balance (capped at SETTLEMENT amount)
    elif t_type == "CHARGEBACK":
        existing_chargebacks = [t for t in chain if t.transaction_type == "CHARGEBACK"]
        total_chargedback    = sum(c.amount for c in existing_chargebacks)
        remaining            = parent.amount - total_chargedback
        if remaining <= 0:
            raise HTTPException(status_code=409, detail="Already fully chargedback")
        if payload.amount is None:
            resolved_amount = remaining
        else:
            if payload.amount <= 0:
                raise HTTPException(status_code=422, detail="Chargeback amount must be positive")
            if payload.amount > remaining:
                raise HTTPException(
                    status_code=422,
                    detail=f"Chargeback amount exceeds the remaining chargebackable balance. "
                           f"Already chargedback: {total_chargedback}, "
                           f"Original settlement: {parent.amount}, "
                           f"Maximum remaining chargeback allowed: {remaining}"
                )
            resolved_amount = payload.amount

    else:
        resolved_amount = parent.amount

    return {
        "transaction_type":      t_type,
        "entry_type":            rules["entry_type"],
        "guid":                  parent.guid,
        "parent_transaction_id": parent.id,
        "user_id":               parent.user_id,
        "amount":                resolved_amount,
        "currency":              parent.currency,
        "fx_rate":               parent.fx_rate,
        "idempotency_key":       payload.idempotency_key or str(uuid.uuid4()),
    }


# ---------------------------------------------------------------
# 7. Lookup helpers
# ---------------------------------------------------------------
def get_user_by_identifier(identifier: str, db: Session) -> User:
    user = db.query(User).filter(User.email_address == identifier).first()
    if not user:
        try:
            guid = uuid.UUID(identifier)
            user = db.query(User).filter(User.guid == guid).first()
        except ValueError:
            pass
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


# ---------------------------------------------------------------
# 7b. Response serialization helper
# ---------------------------------------------------------------

def serialize_transaction(t: Transaction) -> TransactionResponse:
    """
    Convert a Transaction ORM object to a TransactionResponse.
    Resolves user_guid from the SQLAlchemy relationship so it is
    always populated in the response without adding a column to the table.
    """
    return TransactionResponse(
        guid             = t.guid,
        idempotency_key  = t.idempotency_key,
        user_guid        = t.user.guid if t.user else None,
        created_at       = t.created_at,
        amount           = t.amount,
        currency         = t.currency,
        fx_rate          = t.fx_rate,
        entry_type       = t.entry_type,
        transaction_type = t.transaction_type,
    )


# ---------------------------------------------------------------
# 8. Users endpoints
# ---------------------------------------------------------------

@app.get("/users", response_model=list[UserResponse])
def search_users(
    last_name: Optional[str]  = None,
    email:     Optional[str]  = None,
    active:    Optional[bool] = None,
    limit:     int            = Query(100, ge=1, le=1000),
    offset:    int            = Query(0, ge=0),
    db:        Session        = Depends(get_db)
):
    """Return a list of users with optional filters."""
    query = db.query(User)
    if last_name:
        query = query.filter(User.last_name.ilike(f"%{last_name}%"))
    if email:
        query = query.filter(User.email_address == email)
    if active is not None:
        query = query.filter(User.active == active)
    return query.offset(offset).limit(limit).all()


@app.get("/users/{identifier}", response_model=UserResponse)
def get_user(identifier: str, db: Session = Depends(get_db)):
    """Return a single user by GUID or email address."""
    return get_user_by_identifier(identifier, db)


@app.post("/users", response_model=UserResponse, status_code=201)
def create_user(payload: UserCreate, db: Session = Depends(get_db)):
    """Create a new user."""
    if db.query(User).filter(User.email_address == payload.email_address).first():
        raise HTTPException(status_code=409, detail="Email address already in use")
    user = User(**payload.model_dump())
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@app.patch("/users/{user_guid}", response_model=UserResponse)
def update_user(user_guid: uuid.UUID, payload: UserUpdate, db: Session = Depends(get_db)):
    """
    Partially update a user.
    Deactivation is blocked if any transaction is still in progress:
    - An ORDER_CREATED with no AUTHORIZATION or DECLINED yet
    - An AUTHORIZATION with no CAPTURE or VOID yet
    - A CAPTURE with no SETTLEMENT yet
    """
    user = get_user_by_identifier(str(user_guid), db)

    if payload.active is False:

        # 1. ORDER_CREATED with no AUTHORIZATION or DECLINED child
        open_orders = db.query(Transaction).filter(
            Transaction.user_id == user.id,
            Transaction.transaction_type == "ORDER_CREATED"
        ).all()
        for order in open_orders:
            has_auth = db.query(Transaction).filter(
                Transaction.parent_transaction_id == order.id,
                Transaction.transaction_type.in_(["AUTHORIZATION", "DECLINED"])
            ).first()
            if not has_auth:
                raise HTTPException(
                    status_code=409,
                    detail=f"Cannot deactivate user: order {order.idempotency_key} "
                           f"has no AUTHORIZATION or DECLINED yet"
                )

        # 2. AUTHORIZATION with no CAPTURE or VOID child
        open_authorizations = db.query(Transaction).filter(
            Transaction.user_id == user.id,
            Transaction.transaction_type == "AUTHORIZATION"
        ).all()
        for auth in open_authorizations:
            has_resolution = db.query(Transaction).filter(
                Transaction.parent_transaction_id == auth.id,
                Transaction.transaction_type.in_(["CAPTURE", "VOID"])
            ).first()
            if not has_resolution:
                raise HTTPException(
                    status_code=409,
                    detail=f"Cannot deactivate user: authorization {auth.idempotency_key} "
                           f"has no CAPTURE or VOID yet"
                )

        # 3. CAPTURE with no SETTLEMENT child
        open_captures = db.query(Transaction).filter(
            Transaction.user_id == user.id,
            Transaction.transaction_type == "CAPTURE"
        ).all()
        for capture in open_captures:
            has_settlement = db.query(Transaction).filter(
                Transaction.parent_transaction_id == capture.id,
                Transaction.transaction_type == "SETTLEMENT"
            ).first()
            if not has_settlement:
                raise HTTPException(
                    status_code=409,
                    detail=f"Cannot deactivate user: capture {capture.idempotency_key} "
                           f"has no SETTLEMENT yet"
                )

    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


# ---------------------------------------------------------------
# 9. Transactions endpoints
# ---------------------------------------------------------------

@app.post("/transactions", response_model=TransactionResponse, status_code=201)
def create_transaction(payload: TransactionCreate, db: Session = Depends(get_db)):
    """
    Append a new transaction to the immutable ledger.
    - For ORDER_CREATED: provide user_guid, amount, currency, fx_rate
    - For all other types: provide transaction_guid (the shared chain identifier) and transaction_type
    - For REFUND/CHARGEBACK: amount is optional — defaults to the full remaining balance
    - entry_type, parent linkage, and all other fields are derived automatically
    - idempotency_key is auto-generated if not provided
    - If a provided idempotency_key already exists, the existing record is returned silently
    """
    if payload.idempotency_key:
        existing = db.query(Transaction).filter(
            Transaction.idempotency_key == payload.idempotency_key
        ).first()
        if existing:
            return existing

    data = validate_and_build_transaction(payload, db)

    transaction = Transaction(**data)
    db.add(transaction)
    db.commit()
    db.refresh(transaction)
    return serialize_transaction(transaction)


@app.get("/transactions/chain/{chain_guid}", response_model=list[TransactionResponse])
def get_transaction_chain(chain_guid: uuid.UUID, db: Session = Depends(get_db)):
    """
    Return all transactions belonging to a chain, ordered chronologically.
    All transactions in a chain share the same guid (set at ORDER_CREATED).
    """
    chain = db.query(Transaction).filter(
        Transaction.guid == chain_guid
    ).order_by(Transaction.created_at).all()

    if not chain:
        raise HTTPException(status_code=404, detail="No transactions found for this chain guid")
    return [serialize_transaction(t) for t in chain]


@app.get("/transactions/{idempotency_key}", response_model=TransactionResponse)
def get_transaction(idempotency_key: str, db: Session = Depends(get_db)):
    """Return a single transaction by its idempotency_key."""
    transaction = db.query(Transaction).filter(
        Transaction.idempotency_key == idempotency_key
    ).first()
    if not transaction:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return serialize_transaction(transaction)


@app.get("/transactions", response_model=list[TransactionResponse])
def search_transactions(
    user_guid:        Optional[uuid.UUID] = None,
    currency:         Optional[str]       = None,
    transaction_type: Optional[str]       = None,
    entry_type:       Optional[str]       = None,
    accounting_only:  Optional[bool]      = Query(None, description=(
                          "true  = only transactions that affect the balance (SETTLEMENT, REFUND, CHARGEBACK). "
                          "false = only operational transactions with no money movement. "
                          "omit  = return all transactions."
                      )),
    date_from:        Optional[datetime]  = Query(None, description="Filter from this date (inclusive)"),
    date_to:          Optional[datetime]  = Query(None, description="Filter to this date (inclusive)"),
    limit:            int                 = Query(100, ge=1, le=1000),
    offset:           int                 = Query(0, ge=0),
    db:               Session             = Depends(get_db)
):
    """Return a list of transactions with optional filters."""
    query = db.query(Transaction)
    if user_guid:
        user  = get_user_by_identifier(str(user_guid), db)
        query = query.filter(Transaction.user_id == user.id)
    if currency:
        query = query.filter(Transaction.currency == currency.upper())
    if transaction_type:
        query = query.filter(Transaction.transaction_type == transaction_type.upper())
    if entry_type:
        query = query.filter(Transaction.entry_type == entry_type.upper())
    if accounting_only is True:
        query = query.filter(Transaction.entry_type != None)
    elif accounting_only is False:
        query = query.filter(Transaction.entry_type == None)
    if date_from:
        query = query.filter(Transaction.created_at >= date_from)
    if date_to:
        query = query.filter(Transaction.created_at <= date_to)
    return [serialize_transaction(t) for t in query.order_by(Transaction.created_at).offset(offset).limit(limit).all()]


# ---------------------------------------------------------------
# 10. User-specific endpoints
# ---------------------------------------------------------------

@app.get("/users/{identifier}/transactions", response_model=list[TransactionResponse])
def get_user_transactions(
    identifier:       str,
    transaction_type: Optional[str]      = None,
    date_from:        Optional[datetime] = Query(None),
    date_to:          Optional[datetime] = Query(None),
    limit:            int                = Query(100, ge=1, le=1000),
    offset:           int                = Query(0, ge=0),
    db:               Session            = Depends(get_db)
):
    """Return the full transaction history for a user."""
    user  = get_user_by_identifier(identifier, db)
    query = db.query(Transaction).filter(Transaction.user_id == user.id)
    if transaction_type:
        query = query.filter(Transaction.transaction_type == transaction_type.upper())
    if date_from:
        query = query.filter(Transaction.created_at >= date_from)
    if date_to:
        query = query.filter(Transaction.created_at <= date_to)
    return [serialize_transaction(t) for t in query.order_by(Transaction.created_at).offset(offset).limit(limit).all()]


@app.get("/users/{identifier}/balance", response_model=UserBalanceResponse)
def get_user_balance(identifier: str, db: Session = Depends(get_db)):
    """
    Compute the net balance per currency for a user.
    Only transactions with a non-null entry_type affect the balance:
    - SETTLEMENT (CREDIT) → money received by the merchant
    - REFUND     (DEBIT)  → money returned to the customer
    - CHARGEBACK (DEBIT)  → money clawed back by the bank
    Operational states (ORDER_CREATED, AUTHORIZATION, CAPTURE, VOID, DECLINED)
    have entry_type=None and are excluded from balance calculations.
    """
    user = get_user_by_identifier(identifier, db)

    accounting_transactions = db.query(Transaction).filter(
        Transaction.user_id    == user.id,
        Transaction.entry_type != None
    ).all()

    # Aggregate per currency: CREDIT increases balance, DEBIT decreases it
    balances: dict[str, Decimal] = {}
    for t in accounting_transactions:
        if t.currency not in balances:
            balances[t.currency] = Decimal("0")
        if t.entry_type == "CREDIT":
            balances[t.currency] += t.amount
        else:
            balances[t.currency] -= t.amount

    return UserBalanceResponse(
        user_guid=user.guid,
        balances=[CurrencyBalance(currency=c, balance=b) for c, b in balances.items()]
    )