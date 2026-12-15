-- Esquema v2. Dinero en pesos enteros, fechas ISO 'AAAA-MM-DD HH:MM:SS' (hora local).
CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE assets (
    name TEXT PRIMARY KEY,
    data BLOB NOT NULL
);

CREATE TABLE services (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    default_price INTEGER,
    active        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE clients (
    id         INTEGER PRIMARY KEY,
    phone      TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    created_at TEXT
);

CREATE TABLE bills (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id    INTEGER NOT NULL REFERENCES clients(id),
    total        INTEGER NOT NULL CHECK (total >= 0),
    status       TEXT NOT NULL CHECK (status IN ('PENDING', 'PARTIAL', 'DELIVERED', 'VOID')),
    created_at   TEXT NOT NULL,
    delivered_at TEXT,
    voided_at    TEXT,
    void_reason  TEXT
);

CREATE TABLE bill_items (
    id           INTEGER PRIMARY KEY,
    bill_id      INTEGER NOT NULL REFERENCES bills(id),
    qty          INTEGER NOT NULL CHECK (qty > 0),
    service      TEXT NOT NULL,
    description  TEXT NOT NULL,
    value        INTEGER NOT NULL CHECK (value >= 0),
    delivered_at TEXT
);

-- Libro de pagos: cada peso que entra o sale queda con su fecha. Los reportes de caja salen de aquí,
-- así un día ya cerrado nunca cambia después (el error de la v1).
CREATE TABLE payments (
    id         INTEGER PRIMARY KEY,
    bill_id    INTEGER NOT NULL REFERENCES bills(id),
    amount     INTEGER NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('DEPOSIT', 'BALANCE', 'REFUND')),
    created_at TEXT NOT NULL
);

CREATE TABLE audit_log (
    id      INTEGER PRIMARY KEY,
    at      TEXT NOT NULL,
    action  TEXT NOT NULL,
    bill_id INTEGER,
    detail  TEXT
);

CREATE INDEX ix_bills_created ON bills(created_at);
CREATE INDEX ix_bills_client ON bills(client_id, status);
CREATE INDEX ix_bills_status ON bills(status);
CREATE INDEX ix_items_bill ON bill_items(bill_id);
CREATE INDEX ix_items_delivered ON bill_items(delivered_at);
CREATE INDEX ix_pay_created ON payments(created_at);
CREATE INDEX ix_pay_bill ON payments(bill_id);
CREATE INDEX ix_clients_name ON clients(name);

INSERT INTO services (name, default_price) VALUES ('Lavado', NULL), ('Tintura', NULL), ('Arreglo', NULL);
