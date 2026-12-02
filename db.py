import sqlite3
import os
from datetime import datetime
from werkzeug.security import generate_password_hash

DB_PATH = os.environ.get(
    "LAHAB_DB_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "lahab_billing.db")
)


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.executescript("""
    CREATE TABLE IF NOT EXISTS companies (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        short_code TEXT DEFAULT '',
        contact_person TEXT DEFAULT '',
        phone TEXT DEFAULT '',
        address TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS projects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        company_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        division TEXT DEFAULT '',
        contract_value REAL DEFAULT 0,
        status TEXT DEFAULT 'Active',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now')),
        UNIQUE(company_id, name),
        FOREIGN KEY (company_id) REFERENCES companies(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS divisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        short_code TEXT DEFAULT '',
        description TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS bills (
        id TEXT PRIMARY KEY,
        sr TEXT DEFAULT '',
        category TEXT NOT NULL,
        project TEXT NOT NULL,
        ipc TEXT DEFAULT '',
        ipc_date TEXT DEFAULT '',
        billed_amount REAL DEFAULT 0,
        pending_amount REAL DEFAULT 0,
        received_amount REAL DEFAULT 0,
        status TEXT DEFAULT 'Pending',
        cheq_no TEXT DEFAULT '',
        cheq_date TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now')),
        updated_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_id TEXT NOT NULL,
        amount REAL NOT NULL,
        payment_mode TEXT DEFAULT 'Online',
        cheq_no TEXT DEFAULT '',
        payment_date TEXT DEFAULT '',
        cleared INTEGER DEFAULT 1,
        cleared_date TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY (bill_id) REFERENCES bills(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS boq_sheets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        project TEXT DEFAULT '',
        division TEXT DEFAULT '',
        sheet_date TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS boq_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sheet_id INTEGER NOT NULL,
        sort_order INTEGER DEFAULT 0,
        description TEXT NOT NULL,
        item_no TEXT DEFAULT '',
        length REAL DEFAULT 0,
        width REAL DEFAULT 0,
        height REAL DEFAULT 0,
        qty REAL DEFAULT 0,
        unit TEXT DEFAULT '',
        rate REAL DEFAULT 0,
        amount REAL DEFAULT 0,
        FOREIGN KEY (sheet_id) REFERENCES boq_sheets(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS investments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sr TEXT DEFAULT '',
        contract_name TEXT DEFAULT 'Safari Homes',
        details TEXT NOT NULL,
        plot_no TEXT DEFAULT '',
        amount REAL DEFAULT 0,
        received_amount REAL DEFAULT 0,
        status TEXT DEFAULT 'Pending',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS investment_settings (
        key TEXT PRIMARY KEY,
        value TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS deals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        total_deal REAL DEFAULT 0,
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        full_name TEXT NOT NULL,
        role TEXT DEFAULT 'contractor',
        division_scope TEXT DEFAULT 'ALL',
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS cashbook (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        company_id INTEGER,
        project TEXT DEFAULT '',
        tx_type TEXT NOT NULL,
        category TEXT DEFAULT 'General',
        amount REAL NOT NULL,
        payment_mode TEXT DEFAULT 'Cash',
        ref_no TEXT DEFAULT '',
        party_name TEXT DEFAULT '',
        tx_date TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        source_ref TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS employees (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        company_id INTEGER,
        name TEXT NOT NULL,
        designation TEXT DEFAULT '',
        phone TEXT DEFAULT '',
        cnic TEXT DEFAULT '',
        monthly_salary REAL DEFAULT 0,
        project TEXT DEFAULT '',
        join_date TEXT DEFAULT '',
        status TEXT DEFAULT 'Active',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS salary_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        employee_id INTEGER NOT NULL,
        salary_month TEXT NOT NULL,
        payment_type TEXT DEFAULT 'Salary',
        amount REAL NOT NULL,
        payment_mode TEXT DEFAULT 'Cash',
        pay_date TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS vendors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        category TEXT DEFAULT 'General Supplier',
        phone TEXT DEFAULT '',
        address TEXT DEFAULT '',
        opening_balance REAL DEFAULT 0,
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS vendor_transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        vendor_id INTEGER NOT NULL,
        company_id INTEGER,
        project TEXT DEFAULT '',
        tx_type TEXT NOT NULL,
        material_name TEXT DEFAULT '',
        qty REAL DEFAULT 0,
        unit TEXT DEFAULT '',
        rate REAL DEFAULT 0,
        amount REAL NOT NULL,
        payment_mode TEXT DEFAULT 'Credit / Udhaar',
        bill_no TEXT DEFAULT '',
        tx_date TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY (vendor_id) REFERENCES vendors(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS deal_transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        deal_id INTEGER NOT NULL,
        sr TEXT DEFAULT '',
        cheq_no TEXT DEFAULT '',
        amount REAL DEFAULT 0,
        tx_date TEXT DEFAULT '',
        tx_type TEXT DEFAULT 'Bill',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now')),
        FOREIGN KEY (deal_id) REFERENCES deals(id) ON DELETE CASCADE
    );
    """)

    # Safe migrations: add company_id to existing tables if missing
    for tbl in ["divisions", "bills", "boq_sheets", "investments", "deals"]:
        cols = [r["name"] for r in cur.execute(f"PRAGMA table_info({tbl})").fetchall()]
        if "company_id" not in cols:
            cur.execute(f"ALTER TABLE {tbl} ADD COLUMN company_id INTEGER DEFAULT 1")

    # Seed default contractor account if no users exist
    user_count = cur.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count == 0:
        cur.execute(
            """
            INSERT INTO users (username, password_hash, full_name, role, division_scope)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("contractor", generate_password_hash("lahab123"), "Khizer Contractor", "admin", "ALL"),
        )

    conn.commit()
    conn.close()


def recalculate_bill_from_payments(conn, bill_id):
    """Recalculate received_amount, pending_amount, and status for a bill based on its payments."""
    bill = conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
    if not bill:
        return
    rows = conn.execute(
        "SELECT * FROM payments WHERE bill_id = ? ORDER BY payment_date ASC, id ASC",
        (bill_id,),
    ).fetchall()

    total_paid = sum(float(r["amount"] or 0) for r in rows)
    billed = float(bill["billed_amount"] or 0)
    if billed <= 0:
        billed = max(total_paid, float(bill["pending_amount"] or 0) + float(bill["received_amount"] or 0))

    pending = max(0.0, billed - total_paid)

    # Determine status
    has_uncleared_cheque = any(
        (r["payment_mode"] or "").lower() == "cheque" and int(r["cleared"] or 0) == 0
        for r in rows
    )
    if pending <= 0.01 and total_paid > 0:
        status = "Cheque Issued" if has_uncleared_cheque else "Received"
    elif total_paid > 0:
        status = "Cheque Issued" if has_uncleared_cheque else "Partial"
    else:
        status = "Pending"

    latest = rows[-1] if rows else None
    cheq_no = latest["cheq_no"] if latest and latest["cheq_no"] else bill["cheq_no"]
    cheq_date = latest["payment_date"] if latest and latest["payment_date"] else bill["cheq_date"]

    conn.execute(
        """
        UPDATE bills
        SET billed_amount = ?, received_amount = ?, pending_amount = ?,
            status = ?, cheq_no = ?, cheq_date = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            billed,
            total_paid,
            pending,
            status,
            cheq_no,
            cheq_date,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            bill_id,
        ),
    )
