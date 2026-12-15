import io
import json
import os
from datetime import datetime
from flask import Flask, jsonify, render_template, request, send_file, session
from werkzeug.security import check_password_hash, generate_password_hash
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment

from db import get_db, init_db, recalculate_bill_from_payments
from seed_data import seed_all

app = Flask(__name__)
app.secret_key = os.environ.get("LAHAB_SECRET_KEY", "lahab-construction-erp-secret-key-2026")

# Ensure DB tables & default login exist (no sample data auto-seeded)
init_db()


def rows_to_dicts(rows):
    return [dict(r) for r in rows]


@app.before_request
def require_login_for_api():
    if request.path.startswith("/api/"):
        if request.path in ("/api/health", "/api/auth/login", "/api/auth/logout"):
            return None
        if not session.get("user_id"):
            return jsonify({"error": "Authentication required"}), 401
    return None


def get_division_scope():
    return session.get("division_scope") or "ALL"


def get_company_filter():
    cid = request.args.get("company_id", "").strip()
    if cid and cid.isdigit():
        return int(cid)
    return None


# -------------------- COMPANIES & PROJECTS --------------------
@app.route("/api/companies", methods=["GET"])
def get_companies():
    conn = get_db()
    rows = conn.execute("SELECT * FROM companies ORDER BY id ASC").fetchall()
    result = []
    for r in rows:
        d = dict(r)
        agg = conn.execute(
            "SELECT COUNT(*) as bill_count, COALESCE(SUM(pending_amount),0) as pending, COALESCE(SUM(received_amount),0) as received FROM bills WHERE company_id = ?",
            (r["id"],),
        ).fetchone()
        proj_cnt = conn.execute("SELECT COUNT(*) FROM projects WHERE company_id = ?", (r["id"],)).fetchone()[0]
        d["project_count"] = proj_cnt
        d["bill_count"] = agg["bill_count"]
        d["pending_amount"] = agg["pending"]
        d["received_amount"] = agg["received"]
        d["billed_amount"] = agg["pending"] + agg["received"]
        result.append(d)
    conn.close()
    return jsonify(result)


@app.route("/api/companies", methods=["POST"])
def create_company():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Company name is required"}), 400
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO companies (name, short_code, contact_person, phone, address, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (
                name,
                (data.get("short_code") or name[:3].upper()).strip(),
                (data.get("contact_person") or "").strip(),
                (data.get("phone") or "").strip(),
                (data.get("address") or "").strip(),
                (data.get("notes") or "").strip(),
            ),
        )
        cid = cur.lastrowid
        # Create a default General division for the new company so bills work immediately
        conn.execute(
            "INSERT OR IGNORE INTO divisions (name, short_code, description, company_id) VALUES (?, ?, ?, ?)",
            (name, (data.get("short_code") or name[:3].upper()).strip(), f"Main account for {name}", cid),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM companies WHERE id = ?", (cid,)).fetchone()
        return jsonify(dict(row)), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/companies/<int:cid>", methods=["PUT"])
def update_company(cid):
    data = request.get_json(force=True)
    conn = get_db()
    ex = conn.execute("SELECT * FROM companies WHERE id = ?", (cid,)).fetchone()
    if not ex:
        conn.close()
        return jsonify({"error": "Company not found"}), 404
    conn.execute(
        "UPDATE companies SET name=?, short_code=?, contact_person=?, phone=?, address=?, notes=? WHERE id=?",
        (
            (data.get("name", ex["name"])).strip(),
            (data.get("short_code", ex["short_code"])).strip(),
            (data.get("contact_person", ex["contact_person"])).strip(),
            (data.get("phone", ex["phone"])).strip(),
            (data.get("address", ex["address"])).strip(),
            (data.get("notes", ex["notes"])).strip(),
            cid,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM companies WHERE id = ?", (cid,)).fetchone()
    conn.close()
    return jsonify(dict(row))


@app.route("/api/companies/<int:cid>", methods=["DELETE"])
def delete_company(cid):
    conn = get_db()
    comp = conn.execute("SELECT * FROM companies WHERE id = ?", (cid,)).fetchone()
    if not comp:
        conn.close()
        return jsonify({"error": "Company not found"}), 404

    # Clean up linked cashbook source_refs before deleting bills/employees/vendor_transactions
    pay_ids = [r["id"] for r in conn.execute("SELECT p.id FROM payments p JOIN bills b ON b.id = p.bill_id WHERE b.company_id = ?", (cid,)).fetchall()]
    for pid in pay_ids:
        conn.execute("DELETE FROM cashbook WHERE source_ref = ?", (f"PAY-{pid}",))

    sal_ids = [r["id"] for r in conn.execute("SELECT s.id FROM salary_payments s JOIN employees e ON e.id = s.employee_id WHERE e.company_id = ?", (cid,)).fetchall()]
    for sid in sal_ids:
        conn.execute("DELETE FROM cashbook WHERE source_ref = ?", (f"SAL-{sid}",))

    vtx_ids = [r["id"] for r in conn.execute("SELECT id FROM vendor_transactions WHERE company_id = ?", (cid,)).fetchall()]
    for vtid in vtx_ids:
        conn.execute("DELETE FROM cashbook WHERE source_ref = ?", (f"VND-{vtid}",))

    conn.execute("DELETE FROM cashbook WHERE company_id = ?", (cid,))
    conn.execute("DELETE FROM vendor_transactions WHERE company_id = ?", (cid,))
    conn.execute("DELETE FROM employees WHERE company_id = ?", (cid,))
    conn.execute("DELETE FROM deals WHERE company_id = ?", (cid,))
    conn.execute("DELETE FROM investments WHERE company_id = ?", (cid,))
    conn.execute("DELETE FROM boq_sheets WHERE company_id = ?", (cid,))
    conn.execute("DELETE FROM bills WHERE company_id = ?", (cid,))
    conn.execute("DELETE FROM projects WHERE company_id = ?", (cid,))
    conn.execute("DELETE FROM divisions WHERE company_id = ?", (cid,))
    conn.execute("DELETE FROM companies WHERE id = ?", (cid,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


@app.route("/api/projects", methods=["GET"])
def get_projects():
    cid = get_company_filter()
    conn = get_db()
    if cid:
        rows = conn.execute(
            "SELECT p.*, c.name as company_name FROM projects p JOIN companies c ON c.id = p.company_id WHERE p.company_id = ? ORDER BY p.id DESC",
            (cid,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT p.*, c.name as company_name FROM projects p JOIN companies c ON c.id = p.company_id ORDER BY p.company_id ASC, p.id DESC"
        ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        agg = conn.execute(
            "SELECT COUNT(*) as bill_count, COALESCE(SUM(pending_amount),0) as pending, COALESCE(SUM(received_amount),0) as received FROM bills WHERE company_id = ? AND project = ?",
            (r["company_id"], r["name"]),
        ).fetchone()
        d["bill_count"] = agg["bill_count"]
        d["pending_amount"] = agg["pending"]
        d["received_amount"] = agg["received"]
        d["billed_amount"] = agg["pending"] + agg["received"]
        result.append(d)
    conn.close()
    return jsonify(result)


@app.route("/api/projects", methods=["POST"])
def create_project():
    data = request.get_json(force=True)
    cid = int(data.get("company_id") or 1)
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Project name is required"}), 400
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO projects (company_id, name, division, contract_value, status, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (
                cid,
                name,
                (data.get("division") or "").strip(),
                float(data.get("contract_value") or 0),
                (data.get("status") or "Active").strip(),
                (data.get("notes") or "").strip(),
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (cur.lastrowid,)).fetchone()
        return jsonify(dict(row)), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/projects/<int:pid>", methods=["PUT"])
def update_project(pid):
    data = request.get_json(force=True)
    conn = get_db()
    ex = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
    if not ex:
        conn.close()
        return jsonify({"error": "Project not found"}), 404
    new_cid = int(data.get("company_id", ex["company_id"]))
    new_name = (data.get("name", ex["name"])).strip()
    if not new_name:
        conn.close()
        return jsonify({"error": "Project name is required"}), 400
    old_name = ex["name"]
    old_cid = ex["company_id"]
    try:
        conn.execute(
            "UPDATE projects SET company_id=?, name=?, division=?, contract_value=?, status=?, notes=? WHERE id=?",
            (
                new_cid,
                new_name,
                (data.get("division", ex["division"])).strip(),
                float(data.get("contract_value", ex["contract_value"])),
                (data.get("status", ex["status"])).strip(),
                (data.get("notes", ex["notes"])).strip(),
                pid,
            ),
        )
        if old_name != new_name:
            for tbl in ("bills", "cashbook", "vendor_transactions", "employees"):
                conn.execute(
                    f"UPDATE {tbl} SET project = ? WHERE company_id = ? AND project = ?",
                    (new_name, old_cid, old_name),
                )
        conn.commit()
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
        return jsonify(dict(row))
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/projects/<int:pid>", methods=["DELETE"])
def delete_project(pid):
    conn = get_db()
    conn.execute("DELETE FROM projects WHERE id = ?", (pid,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


# -------------------- AUTH & USERS --------------------
@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    data = request.get_json(force=True)
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""
    if not username or not password:
        return jsonify({"error": "Username and password are required"}), 400

    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE LOWER(username) = ?", (username,)).fetchone()
    conn.close()
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid username or password"}), 401

    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["full_name"] = user["full_name"]
    session["role"] = user["role"]
    session["division_scope"] = user["division_scope"] or "ALL"

    return jsonify({
        "id": user["id"],
        "username": user["username"],
        "full_name": user["full_name"],
        "role": user["role"],
        "division_scope": session["division_scope"],
    })


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    session.clear()
    return jsonify({"logged_out": True})


@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    return jsonify({
        "id": session.get("user_id"),
        "username": session.get("username"),
        "full_name": session.get("full_name"),
        "role": session.get("role"),
        "division_scope": get_division_scope(),
    })


@app.route("/api/auth/change-password", methods=["POST"])
def auth_change_password():
    data = request.get_json(force=True)
    old_pw = data.get("old_password") or ""
    new_pw = data.get("new_password") or ""
    if len(new_pw) < 4:
        return jsonify({"error": "New password must be at least 4 characters"}), 400

    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    if not user or not check_password_hash(user["password_hash"], old_pw):
        conn.close()
        return jsonify({"error": "Current password is incorrect"}), 400

    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new_pw), user["id"]))
    conn.commit()
    conn.close()
    return jsonify({"updated": True})


@app.route("/api/users", methods=["GET"])
def list_users():
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    rows = conn.execute("SELECT id, username, full_name, role, division_scope, created_at FROM users ORDER BY id ASC").fetchall()
    conn.close()
    return jsonify(rows_to_dicts(rows))


@app.route("/api/users", methods=["POST"])
def create_user():
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(force=True)
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""
    full_name = (data.get("full_name") or "").strip()
    role = data.get("role") or "contractor"
    division_scope = (data.get("division_scope") or "ALL").strip()
    if not username or not password or not full_name:
        return jsonify({"error": "Username, full name, and password are required"}), 400

    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, full_name, role, division_scope) VALUES (?, ?, ?, ?, ?)",
            (username, generate_password_hash(password), full_name, role, division_scope),
        )
        conn.commit()
        row = conn.execute("SELECT id, username, full_name, role, division_scope, created_at FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        return jsonify(dict(row)), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/users/<int:uid>", methods=["PUT"])
def update_user(uid):
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(force=True)
    conn = get_db()
    ex = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    if not ex:
        conn.close()
        return jsonify({"error": "User not found"}), 404
    full_name = (data.get("full_name", ex["full_name"])).strip()
    role = data.get("role", ex["role"])
    division_scope = (data.get("division_scope", ex["division_scope"])).strip()
    new_pw = data.get("password") or ""
    if new_pw:
        conn.execute(
            "UPDATE users SET full_name=?, role=?, division_scope=?, password_hash=? WHERE id=?",
            (full_name, role, division_scope, generate_password_hash(new_pw), uid),
        )
    else:
        conn.execute(
            "UPDATE users SET full_name=?, role=?, division_scope=? WHERE id=?",
            (full_name, role, division_scope, uid),
        )
    conn.commit()
    row = conn.execute("SELECT id, username, full_name, role, division_scope, created_at FROM users WHERE id = ?", (uid,)).fetchone()
    conn.close()
    return jsonify(dict(row))


@app.route("/api/users/<int:uid>", methods=["DELETE"])
def delete_user(uid):
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    if uid == session.get("user_id"):
        return jsonify({"error": "You cannot delete your own active account"}), 400
    conn = get_db()
    conn.execute("DELETE FROM users WHERE id = ?", (uid,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


@app.route("/")
def index():
    resp = app.make_response(render_template("index.html"))
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp


@app.route("/api/health")
def health():
    return jsonify({"status": "ok", "time": datetime.now().isoformat()})


# -------------------- DIVISIONS --------------------
@app.route("/api/divisions", methods=["GET"])
def get_divisions():
    scope = get_division_scope()
    cid = get_company_filter()
    conn = get_db()
    sql = "SELECT * FROM divisions WHERE 1=1"
    params = []
    if cid:
        sql += " AND company_id = ?"
        params.append(cid)
    if scope != "ALL":
        sql += " AND name = ?"
        params.append(scope)
    sql += " ORDER BY id ASC"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return jsonify(rows_to_dicts(rows))


@app.route("/api/divisions", methods=["POST"])
def add_division():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Division name is required"}), 400
    short_code = (data.get("short_code") or name[:3].upper()).strip()
    desc = (data.get("description") or "").strip()
    company_id = int(data.get("company_id") or 1)
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO divisions (name, short_code, description, company_id) VALUES (?, ?, ?, ?)",
            (name, short_code, desc, company_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM divisions WHERE id = ?", (cur.lastrowid,)).fetchone()
        return jsonify(dict(row)), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/divisions/<int:div_id>", methods=["DELETE"])
def delete_division(div_id):
    conn = get_db()
    div = conn.execute("SELECT * FROM divisions WHERE id = ?", (div_id,)).fetchone()
    if not div:
        conn.close()
        return jsonify({"error": "Division not found"}), 404
    in_use = conn.execute("SELECT COUNT(*) FROM bills WHERE category = ?", (div["name"],)).fetchone()[0]
    if in_use > 0:
        conn.close()
        return jsonify({"error": f"Cannot delete: {in_use} bills belong to this division"}), 400
    conn.execute("DELETE FROM divisions WHERE id = ?", (div_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


# -------------------- BILLS / IPC LEDGER --------------------
@app.route("/api/bills", methods=["GET"])
def get_bills():
    scope = get_division_scope()
    cid = get_company_filter()
    conn = get_db()
    sql = """
        SELECT b.*, COALESCE(c.name, 'Lahab Construction') as company_name
        FROM bills b
        LEFT JOIN companies c ON c.id = b.company_id
        WHERE 1=1
    """
    params = []
    if cid:
        sql += " AND b.company_id = ?"
        params.append(cid)
    if scope != "ALL":
        sql += " AND b.category = ?"
        params.append(scope)
    sql += " ORDER BY b.ipc_date DESC, b.sr DESC"
    bills = conn.execute(sql, params).fetchall()
    pay_counts = conn.execute(
        "SELECT bill_id, COUNT(*) as cnt FROM payments GROUP BY bill_id"
    ).fetchall()
    cnt_map = {r["bill_id"]: r["cnt"] for r in pay_counts}
    result = []
    for b in bills:
        d = dict(b)
        d["payment_count"] = cnt_map.get(d["id"], 0)
        result.append(d)
    conn.close()
    return jsonify(result)


@app.route("/api/bills", methods=["POST"])
def create_bill():
    data = request.get_json(force=True)
    category = (data.get("category") or "").strip()
    project = (data.get("project") or "").strip()
    if not category or not project:
        return jsonify({"error": "Division and Project are required"}), 400

    bill_id = (data.get("id") or f"REC-{int(datetime.now().timestamp() * 1000)}").strip()
    company_id = int(data.get("company_id") or 1)
    pending = float(data.get("pending_amount") or 0)
    received = float(data.get("received_amount") or 0)
    billed = float(data.get("billed_amount") or (pending + received))
    status = data.get("status") or ("Received" if pending == 0 and received > 0 else "Pending")
    cheq_no = (data.get("cheq_no") or "").strip()
    cheq_date = (data.get("cheq_date") or "").strip()

    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO projects (company_id, name, division) VALUES (?, ?, ?)", (company_id, project, category))
    conn.execute(
        """
        INSERT INTO bills (id, sr, company_id, category, project, ipc, ipc_date, billed_amount, pending_amount, received_amount, status, cheq_no, cheq_date, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            bill_id,
            str(data.get("sr") or "").strip(),
            company_id,
            category,
            project,
            str(data.get("ipc") or "").strip(),
            data.get("ipc_date") or "",
            billed,
            pending,
            received,
            status,
            cheq_no,
            cheq_date,
            (data.get("notes") or "").strip(),
        ),
    )

    if received > 0:
        mode = "Cheque" if status == "Cheque Issued" else "Online"
        cleared = 0 if status == "Cheque Issued" else 1
        conn.execute(
            """
            INSERT INTO payments (bill_id, amount, payment_mode, cheq_no, payment_date, cleared, cleared_date, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (bill_id, received, mode, cheq_no, cheq_date or datetime.now().strftime("%Y-%m-%d"), cleared, cheq_date if cleared else "", "Initial payment"),
        )

    conn.commit()
    row = conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@app.route("/api/bills/<bill_id>", methods=["PUT"])
def update_bill(bill_id):
    data = request.get_json(force=True)
    conn = get_db()
    existing = conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
    if not existing:
        conn.close()
        return jsonify({"error": "Bill not found"}), 404

    pending = float(data.get("pending_amount", existing["pending_amount"]))
    received = float(data.get("received_amount", existing["received_amount"]))
    billed = float(data.get("billed_amount", pending + received))

    conn.execute(
        """
        UPDATE bills SET
            sr = ?, company_id = ?, category = ?, project = ?, ipc = ?, ipc_date = ?,
            billed_amount = ?, pending_amount = ?, received_amount = ?,
            status = ?, cheq_no = ?, cheq_date = ?, notes = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            str(data.get("sr", existing["sr"])).strip(),
            int(data.get("company_id", existing["company_id"] or 1)),
            data.get("category", existing["category"]).strip(),
            data.get("project", existing["project"]).strip(),
            str(data.get("ipc", existing["ipc"])).strip(),
            data.get("ipc_date", existing["ipc_date"]),
            billed,
            pending,
            received,
            data.get("status", existing["status"]),
            str(data.get("cheq_no", existing["cheq_no"])).strip(),
            data.get("cheq_date", existing["cheq_date"]),
            str(data.get("notes", existing["notes"])).strip(),
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            bill_id,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))


@app.route("/api/bills/<bill_id>", methods=["DELETE"])
def delete_bill(bill_id):
    conn = get_db()
    pay_ids = [r["id"] for r in conn.execute("SELECT id FROM payments WHERE bill_id = ?", (bill_id,)).fetchall()]
    for pid in pay_ids:
        conn.execute("DELETE FROM cashbook WHERE source_ref = ?", (f"PAY-{pid}",))
    conn.execute("DELETE FROM bills WHERE id = ?", (bill_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


# -------------------- PARTIAL PAYMENTS & CHEQUES --------------------
@app.route("/api/bills/<bill_id>/payments", methods=["GET"])
def get_bill_payments(bill_id):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM payments WHERE bill_id = ? ORDER BY payment_date DESC, id DESC",
        (bill_id,),
    ).fetchall()
    conn.close()
    return jsonify(rows_to_dicts(rows))


@app.route("/api/bills/<bill_id>/payments", methods=["POST"])
def add_bill_payment(bill_id):
    data = request.get_json(force=True)
    amount = float(data.get("amount") or 0)
    if amount <= 0:
        return jsonify({"error": "Payment amount must be greater than 0"}), 400

    mode = data.get("payment_mode") or "Online"
    cheq_no = (data.get("cheq_no") or "").strip()
    pay_date = data.get("payment_date") or datetime.now().strftime("%Y-%m-%d")
    cleared = 0 if (mode.lower() == "cheque" and not data.get("cleared")) else 1
    cleared_date = pay_date if cleared else ""
    notes = (data.get("notes") or "").strip()

    conn = get_db()
    bill = conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
    if not bill:
        conn.close()
        return jsonify({"error": "Bill not found"}), 404

    cur_pay = conn.execute(
        """
        INSERT INTO payments (bill_id, amount, payment_mode, cheq_no, payment_date, cleared, cleared_date, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (bill_id, amount, mode, cheq_no, pay_date, cleared, cleared_date, notes),
    )
    pay_id = cur_pay.lastrowid
    conn.execute(
        """
        INSERT INTO cashbook (company_id, project, tx_type, category, amount, payment_mode, ref_no, party_name, tx_date, notes, source_ref)
        VALUES (?, ?, 'IN', 'Client IPC Payment', ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            bill["company_id"],
            bill["project"],
            amount,
            mode,
            cheq_no,
            bill["category"],
            pay_date,
            f"IPC {bill['ipc'] or '-'} {notes}".strip(),
            f"PAY-{pay_id}",
        ),
    )
    recalculate_bill_from_payments(conn, bill_id)
    conn.commit()
    updated_bill = dict(conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone())
    payments = rows_to_dicts(
        conn.execute("SELECT * FROM payments WHERE bill_id = ? ORDER BY payment_date DESC, id DESC", (bill_id,)).fetchall()
    )
    conn.close()
    return jsonify({"bill": updated_bill, "payments": payments}), 201


@app.route("/api/payments/<int:pay_id>", methods=["DELETE"])
def delete_payment(pay_id):
    conn = get_db()
    p = conn.execute("SELECT * FROM payments WHERE id = ?", (pay_id,)).fetchone()
    if not p:
        conn.close()
        return jsonify({"error": "Payment not found"}), 404
    bill_id = p["bill_id"]
    conn.execute("DELETE FROM payments WHERE id = ?", (pay_id,))
    conn.execute("DELETE FROM cashbook WHERE source_ref = ?", (f"PAY-{pay_id}",))
    recalculate_bill_from_payments(conn, bill_id)
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


@app.route("/api/cheques", methods=["GET"])
def get_cheques():
    scope = get_division_scope()
    cid = get_company_filter()
    conn = get_db()
    sql = """
        SELECT p.*, b.category, b.project, b.ipc, b.sr, b.company_id
        FROM payments p
        JOIN bills b ON b.id = p.bill_id
        WHERE LOWER(p.payment_mode) = 'cheque'
    """
    params = []
    if cid:
        sql += " AND b.company_id = ?"
        params.append(cid)
    if scope != "ALL":
        sql += " AND b.category = ?"
        params.append(scope)
    sql += " ORDER BY p.cleared ASC, p.payment_date DESC, p.id DESC"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return jsonify(rows_to_dicts(rows))


@app.route("/api/cheques/<int:pay_id>/clear", methods=["POST"])
def toggle_cheque_clear(pay_id):
    data = request.get_json(silent=True) or {}
    conn = get_db()
    p = conn.execute("SELECT * FROM payments WHERE id = ?", (pay_id,)).fetchone()
    if not p:
        conn.close()
        return jsonify({"error": "Cheque payment not found"}), 404

    new_cleared = 0 if int(p["cleared"] or 0) == 1 else 1
    cleared_date = data.get("cleared_date") or datetime.now().strftime("%Y-%m-%d")
    if new_cleared == 0:
        cleared_date = ""

    conn.execute(
        "UPDATE payments SET cleared = ?, cleared_date = ? WHERE id = ?",
        (new_cleared, cleared_date, pay_id),
    )
    recalculate_bill_from_payments(conn, p["bill_id"])
    conn.commit()
    conn.close()
    return jsonify({"cleared": new_cleared, "cleared_date": cleared_date})


# -------------------- BOQ / EXTRA WORK --------------------
@app.route("/api/boq", methods=["GET"])
def get_boq_sheets():
    cid = get_company_filter()
    conn = get_db()
    if cid:
        sheets = conn.execute("SELECT * FROM boq_sheets WHERE company_id = ? ORDER BY id DESC", (cid,)).fetchall()
    else:
        sheets = conn.execute("SELECT * FROM boq_sheets ORDER BY id DESC").fetchall()
    res = []
    for s in sheets:
        d = dict(s)
        agg = conn.execute(
            "SELECT COUNT(*) as item_count, COALESCE(SUM(amount), 0) as total_amount FROM boq_items WHERE sheet_id = ?",
            (s["id"],),
        ).fetchone()
        d["item_count"] = agg["item_count"]
        d["total_amount"] = agg["total_amount"]
        res.append(d)
    conn.close()
    return jsonify(res)


@app.route("/api/boq/<int:sheet_id>", methods=["GET"])
def get_boq_detail(sheet_id):
    conn = get_db()
    sheet = conn.execute("SELECT * FROM boq_sheets WHERE id = ?", (sheet_id,)).fetchone()
    if not sheet:
        conn.close()
        return jsonify({"error": "BOQ sheet not found"}), 404
    items = conn.execute(
        "SELECT * FROM boq_items WHERE sheet_id = ? ORDER BY sort_order ASC, id ASC",
        (sheet_id,),
    ).fetchall()
    d = dict(sheet)
    d["items"] = rows_to_dicts(items)
    d["total_amount"] = sum(float(i["amount"] or 0) for i in d["items"])
    conn.close()
    return jsonify(d)


@app.route("/api/boq", methods=["POST"])
def create_boq_sheet():
    data = request.get_json(force=True)
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"error": "Sheet title is required"}), 400
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO boq_sheets (company_id, title, project, division, sheet_date, notes) VALUES (?, ?, ?, ?, ?, ?)",
        (
            int(data.get("company_id") or 1),
            title,
            (data.get("project") or "").strip(),
            (data.get("division") or "").strip(),
            data.get("sheet_date") or datetime.now().strftime("%Y-%m-%d"),
            (data.get("notes") or "").strip(),
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM boq_sheets WHERE id = ?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@app.route("/api/boq/<int:sheet_id>", methods=["DELETE"])
def delete_boq_sheet(sheet_id):
    conn = get_db()
    conn.execute("DELETE FROM boq_sheets WHERE id = ?", (sheet_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


@app.route("/api/boq/<int:sheet_id>/items", methods=["POST"])
def add_boq_item(sheet_id):
    data = request.get_json(force=True)
    desc = (data.get("description") or "").strip()
    if not desc:
        return jsonify({"error": "Description is required"}), 400
    length = float(data.get("length") or 0)
    width = float(data.get("width") or 0)
    height = float(data.get("height") or 0)
    qty = float(data.get("qty") or 0)
    rate = float(data.get("rate") or 0)
    amount = float(data.get("amount") or (qty * rate))

    conn = get_db()
    max_ord = conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM boq_items WHERE sheet_id = ?", (sheet_id,)).fetchone()[0]
    cur = conn.execute(
        """
        INSERT INTO boq_items (sheet_id, sort_order, description, item_no, length, width, height, qty, unit, rate, amount)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (sheet_id, max_ord + 1, desc, str(data.get("item_no") or ""), length, width, height, qty, (data.get("unit") or "").strip(), rate, amount),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM boq_items WHERE id = ?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@app.route("/api/boq/items/<int:item_id>", methods=["PUT"])
def update_boq_item(item_id):
    data = request.get_json(force=True)
    conn = get_db()
    ex = conn.execute("SELECT * FROM boq_items WHERE id = ?", (item_id,)).fetchone()
    if not ex:
        conn.close()
        return jsonify({"error": "Item not found"}), 404
    qty = float(data.get("qty", ex["qty"]))
    rate = float(data.get("rate", ex["rate"]))
    amount = float(data.get("amount", qty * rate))
    conn.execute(
        """
        UPDATE boq_items SET description=?, item_no=?, length=?, width=?, height=?, qty=?, unit=?, rate=?, amount=?
        WHERE id=?
        """,
        (
            (data.get("description", ex["description"])).strip(),
            str(data.get("item_no", ex["item_no"])).strip(),
            float(data.get("length", ex["length"])),
            float(data.get("width", ex["width"])),
            float(data.get("height", ex["height"])),
            qty,
            (data.get("unit", ex["unit"])).strip(),
            rate,
            amount,
            item_id,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM boq_items WHERE id = ?", (item_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))


@app.route("/api/boq/items/<int:item_id>", methods=["DELETE"])
def delete_boq_item(item_id):
    conn = get_db()
    conn.execute("DELETE FROM boq_items WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


@app.route("/api/boq/<int:sheet_id>/post-to-bill", methods=["POST"])
def post_boq_to_bill(sheet_id):
    conn = get_db()
    sheet = conn.execute("SELECT * FROM boq_sheets WHERE id = ?", (sheet_id,)).fetchone()
    if not sheet:
        conn.close()
        return jsonify({"error": "Sheet not found"}), 404
    total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM boq_items WHERE sheet_id = ?", (sheet_id,)).fetchone()[0]
    company_id = sheet["company_id"] or 1
    comp = conn.execute("SELECT name FROM companies WHERE id = ?", (company_id,)).fetchone()
    division = sheet["division"] or (comp["name"] if comp else "General")
    proj_name = f"EXTRA WORK ({sheet['project'] or sheet['title']})"
    bill_id = f"BOQ-{sheet_id}-{int(datetime.now().timestamp())}"
    conn.execute("INSERT OR IGNORE INTO divisions (name, short_code, company_id) VALUES (?, ?, ?)", (division, division[:3].upper(), company_id))
    conn.execute("INSERT OR IGNORE INTO projects (company_id, name, division) VALUES (?, ?, ?)", (company_id, proj_name, division))
    conn.execute(
        """
        INSERT INTO bills (id, sr, company_id, category, project, ipc, ipc_date, billed_amount, pending_amount, received_amount, status, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            bill_id,
            "",
            company_id,
            division,
            proj_name,
            sheet["title"],
            sheet["sheet_date"] or datetime.now().strftime("%Y-%m-%d"),
            total,
            total,
            0.0,
            "Pending",
            f"Posted from BOQ Sheet: {sheet['title']}",
        ),
    )
    conn.commit()
    conn.close()
    return jsonify({"bill_id": bill_id, "amount": total, "company_id": company_id}), 201


# -------------------- INVESTMENTS --------------------
@app.route("/api/investments", methods=["GET"])
def get_investments():
    cid = get_company_filter()
    conn = get_db()
    if cid:
        items = rows_to_dicts(conn.execute("SELECT * FROM investments WHERE company_id = ? ORDER BY CAST(sr AS INTEGER) ASC, id ASC", (cid,)).fetchall())
    else:
        items = rows_to_dicts(conn.execute("SELECT * FROM investments ORDER BY CAST(sr AS INTEGER) ASC, id ASC").fetchall())
    settings_rows = conn.execute("SELECT * FROM investment_settings").fetchall()
    settings = {r["key"]: r["value"] for r in settings_rows}
    conn.close()

    base_total = sum(float(i["amount"] or 0) for i in items)
    received_total = sum(float(i["received_amount"] or 0) for i in items)
    speed_money = float(settings.get("speed_money") or 0)
    profit_pct = float(settings.get("profit_percent") or 0)
    younas_amt = float(settings.get("younas_amount") or 0)

    subtotal_with_speed = base_total + speed_money
    profit_amt = round((subtotal_with_speed - speed_money - 137200) * (profit_pct / 100.0), 2) if profit_pct else 0
    grand_total = base_total + speed_money + profit_amt
    balance = grand_total - received_total

    return jsonify({
        "items": items,
        "settings": {
            "speed_money": speed_money,
            "profit_percent": profit_pct,
            "younas_amount": younas_amt,
        },
        "summary": {
            "base_total": base_total,
            "speed_money": speed_money,
            "profit_amount": profit_amt,
            "grand_total": grand_total,
            "received_total": received_total,
            "balance": balance,
            "after_younas": grand_total - younas_amt,
        },
    })


@app.route("/api/investments", methods=["POST"])
def add_investment():
    data = request.get_json(force=True)
    details = (data.get("details") or "").strip()
    if not details:
        return jsonify({"error": "Details required"}), 400
    amt = float(data.get("amount") or 0)
    rec = float(data.get("received_amount") or 0)
    status = data.get("status") or ("Received" if rec >= amt and amt > 0 else ("Partial" if rec > 0 else "Pending"))
    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO investments (company_id, sr, contract_name, details, plot_no, amount, received_amount, status, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(data.get("company_id") or 1),
            str(data.get("sr") or ""),
            (data.get("contract_name") or "Safari Homes").strip(),
            details,
            str(data.get("plot_no") or "").strip(),
            amt,
            rec,
            status,
            (data.get("notes") or "").strip(),
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM investments WHERE id = ?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@app.route("/api/investments/<int:inv_id>", methods=["PUT"])
def update_investment(inv_id):
    data = request.get_json(force=True)
    conn = get_db()
    ex = conn.execute("SELECT * FROM investments WHERE id = ?", (inv_id,)).fetchone()
    if not ex:
        conn.close()
        return jsonify({"error": "Investment item not found"}), 404
    amt = float(data.get("amount", ex["amount"]))
    rec = float(data.get("received_amount", ex["received_amount"]))
    status = data.get("status") or ("Received" if rec >= amt and amt > 0 else ("Partial" if rec > 0 else "Pending"))
    conn.execute(
        """
        UPDATE investments SET sr=?, contract_name=?, details=?, plot_no=?, amount=?, received_amount=?, status=?, notes=?
        WHERE id=?
        """,
        (
            str(data.get("sr", ex["sr"])),
            data.get("contract_name", ex["contract_name"]),
            data.get("details", ex["details"]),
            str(data.get("plot_no", ex["plot_no"])),
            amt,
            rec,
            status,
            data.get("notes", ex["notes"]),
            inv_id,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM investments WHERE id = ?", (inv_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))


@app.route("/api/investments/<int:inv_id>", methods=["DELETE"])
def delete_investment(inv_id):
    conn = get_db()
    conn.execute("DELETE FROM investments WHERE id = ?", (inv_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


@app.route("/api/investments/settings", methods=["PUT"])
def update_investment_settings():
    data = request.get_json(force=True)
    conn = get_db()
    for k in ["speed_money", "profit_percent", "younas_amount"]:
        if k in data:
            conn.execute("INSERT OR REPLACE INTO investment_settings (key, value) VALUES (?, ?)", (k, str(data[k])))
    conn.commit()
    conn.close()
    return jsonify({"updated": True})


# -------------------- DEALS --------------------
@app.route("/api/deals", methods=["GET"])
def get_deals():
    cid = get_company_filter()
    conn = get_db()
    if cid:
        deals = rows_to_dicts(conn.execute("SELECT * FROM deals WHERE company_id = ? ORDER BY id DESC", (cid,)).fetchall())
    else:
        deals = rows_to_dicts(conn.execute("SELECT * FROM deals ORDER BY id DESC").fetchall())
    for d in deals:
        txs = rows_to_dicts(
            conn.execute("SELECT * FROM deal_transactions WHERE deal_id = ? ORDER BY CAST(sr AS INTEGER) ASC, id ASC", (d["id"],)).fetchall()
        )
        d["transactions"] = txs
        d["total_received"] = sum(float(t["amount"] or 0) for t in txs)
        d["balance"] = float(d["total_deal"] or 0) - d["total_received"]
    conn.close()
    return jsonify(deals)


@app.route("/api/deals", methods=["POST"])
def create_deal():
    data = request.get_json(force=True)
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"error": "Deal title required"}), 400
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO deals (company_id, title, total_deal, notes) VALUES (?, ?, ?, ?)",
        (int(data.get("company_id") or 1), title, float(data.get("total_deal") or 0), (data.get("notes") or "").strip()),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM deals WHERE id = ?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@app.route("/api/deals/<int:deal_id>", methods=["DELETE"])
def delete_deal(deal_id):
    conn = get_db()
    conn.execute("DELETE FROM deals WHERE id = ?", (deal_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


@app.route("/api/deals/<int:deal_id>/transactions", methods=["POST"])
def add_deal_tx(deal_id):
    data = request.get_json(force=True)
    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO deal_transactions (deal_id, sr, cheq_no, amount, tx_date, tx_type, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            deal_id,
            str(data.get("sr") or ""),
            (data.get("cheq_no") or "").strip(),
            float(data.get("amount") or 0),
            data.get("tx_date") or datetime.now().strftime("%Y-%m-%d"),
            (data.get("tx_type") or "Bill").strip(),
            (data.get("notes") or "").strip(),
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM deal_transactions WHERE id = ?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@app.route("/api/deal-transactions/<int:tx_id>", methods=["DELETE"])
def delete_deal_tx(tx_id):
    conn = get_db()
    conn.execute("DELETE FROM deal_transactions WHERE id = ?", (tx_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


# -------------------- CASHBOOK (MONEY IN / OUT) --------------------
@app.route("/api/cashbook", methods=["GET"])
def get_cashbook():
    cid = get_company_filter()
    conn = get_db()
    sql = """
        SELECT cb.*, COALESCE(c.name, 'General / Office') as company_name
        FROM cashbook cb
        LEFT JOIN companies c ON c.id = cb.company_id
        WHERE 1=1
    """
    params = []
    if cid:
        sql += " AND cb.company_id = ?"
        params.append(cid)
    sql += " ORDER BY cb.tx_date ASC, cb.id ASC"
    rows = rows_to_dicts(conn.execute(sql, params).fetchall())
    conn.close()

    running = 0.0
    total_in = 0.0
    total_out = 0.0
    for r in rows:
        amt = float(r["amount"] or 0)
        if r["tx_type"] == "IN":
            total_in += amt
            running += amt
        else:
            total_out += amt
            running -= amt
        r["running_balance"] = running

    rows.reverse()  # Show latest first in UI
    return jsonify({
        "entries": rows,
        "summary": {
            "total_in": total_in,
            "total_out": total_out,
            "net_balance": total_in - total_out,
            "count": len(rows),
        },
    })


@app.route("/api/cashbook", methods=["POST"])
def add_cashbook_entry():
    data = request.get_json(force=True)
    tx_type = (data.get("tx_type") or "OUT").upper()
    if tx_type not in ("IN", "OUT"):
        return jsonify({"error": "tx_type must be IN or OUT"}), 400
    amount = float(data.get("amount") or 0)
    if amount <= 0:
        return jsonify({"error": "Amount must be greater than 0"}), 400

    cid = data.get("company_id")
    company_id = int(cid) if cid and str(cid).isdigit() else None
    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO cashbook (company_id, project, tx_type, category, amount, payment_mode, ref_no, party_name, tx_date, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            company_id,
            (data.get("project") or "").strip(),
            tx_type,
            (data.get("category") or "General").strip(),
            amount,
            (data.get("payment_mode") or "Cash").strip(),
            (data.get("ref_no") or "").strip(),
            (data.get("party_name") or "").strip(),
            data.get("tx_date") or datetime.now().strftime("%Y-%m-%d"),
            (data.get("notes") or "").strip(),
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM cashbook WHERE id = ?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@app.route("/api/cashbook/<int:cb_id>", methods=["DELETE"])
def delete_cashbook_entry(cb_id):
    conn = get_db()
    conn.execute("DELETE FROM cashbook WHERE id = ?", (cb_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


# -------------------- EMPLOYEES & SALARIES --------------------
@app.route("/api/employees", methods=["GET"])
def get_employees():
    cid = get_company_filter()
    conn = get_db()
    if cid:
        rows = conn.execute(
            "SELECT e.*, COALESCE(c.name, 'General / All') as company_name FROM employees e LEFT JOIN companies c ON c.id = e.company_id WHERE e.company_id = ? ORDER BY e.id DESC",
            (cid,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT e.*, COALESCE(c.name, 'General / All') as company_name FROM employees e LEFT JOIN companies c ON c.id = e.company_id ORDER BY e.id DESC"
        ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        paid_total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM salary_payments WHERE employee_id = ?", (r["id"],)).fetchone()[0]
        d["total_paid"] = paid_total
        result.append(d)
    conn.close()
    return jsonify(result)


@app.route("/api/employees", methods=["POST"])
def create_employee():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Employee name is required"}), 400
    cid = data.get("company_id")
    company_id = int(cid) if cid and str(cid).isdigit() else None
    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO employees (company_id, name, designation, phone, cnic, monthly_salary, project, join_date, status, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            company_id,
            name,
            (data.get("designation") or "").strip(),
            (data.get("phone") or "").strip(),
            (data.get("cnic") or "").strip(),
            float(data.get("monthly_salary") or 0),
            (data.get("project") or "").strip(),
            data.get("join_date") or datetime.now().strftime("%Y-%m-%d"),
            (data.get("status") or "Active").strip(),
            (data.get("notes") or "").strip(),
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM employees WHERE id = ?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@app.route("/api/employees/<int:emp_id>", methods=["PUT"])
def update_employee(emp_id):
    data = request.get_json(force=True)
    conn = get_db()
    ex = conn.execute("SELECT * FROM employees WHERE id = ?", (emp_id,)).fetchone()
    if not ex:
        conn.close()
        return jsonify({"error": "Employee not found"}), 404
    cid = data.get("company_id", ex["company_id"])
    company_id = int(cid) if cid and str(cid).isdigit() else None
    conn.execute(
        """
        UPDATE employees SET company_id=?, name=?, designation=?, phone=?, cnic=?, monthly_salary=?, project=?, join_date=?, status=?, notes=?
        WHERE id=?
        """,
        (
            company_id,
            (data.get("name", ex["name"])).strip(),
            (data.get("designation", ex["designation"])).strip(),
            (data.get("phone", ex["phone"])).strip(),
            (data.get("cnic", ex["cnic"])).strip(),
            float(data.get("monthly_salary", ex["monthly_salary"])),
            (data.get("project", ex["project"])).strip(),
            data.get("join_date", ex["join_date"]),
            (data.get("status", ex["status"])).strip(),
            (data.get("notes", ex["notes"])).strip(),
            emp_id,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM employees WHERE id = ?", (emp_id,)).fetchone()
    conn.close()
    return jsonify(dict(row))


@app.route("/api/employees/<int:emp_id>", methods=["DELETE"])
def delete_employee(emp_id):
    conn = get_db()
    sal_ids = [r["id"] for r in conn.execute("SELECT id FROM salary_payments WHERE employee_id = ?", (emp_id,)).fetchall()]
    for sid in sal_ids:
        conn.execute("DELETE FROM cashbook WHERE source_ref = ?", (f"SAL-{sid}",))
    conn.execute("DELETE FROM employees WHERE id = ?", (emp_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


@app.route("/api/salaries", methods=["GET"])
def get_salaries():
    month = request.args.get("month", "").strip()
    cid = get_company_filter()
    conn = get_db()
    sql = """
        SELECT s.*, e.name as employee_name, e.designation, e.project, e.company_id
        FROM salary_payments s
        JOIN employees e ON e.id = s.employee_id
        WHERE 1=1
    """
    params = []
    if month:
        sql += " AND s.salary_month = ?"
        params.append(month)
    if cid:
        sql += " AND e.company_id = ?"
        params.append(cid)
    sql += " ORDER BY s.pay_date DESC, s.id DESC"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return jsonify(rows_to_dicts(rows))


@app.route("/api/salaries", methods=["POST"])
def pay_salary():
    data = request.get_json(force=True)
    emp_id = int(data.get("employee_id") or 0)
    amount = float(data.get("amount") or 0)
    if not emp_id or amount <= 0:
        return jsonify({"error": "Employee and positive amount are required"}), 400

    salary_month = (data.get("salary_month") or datetime.now().strftime("%Y-%m")).strip()
    pay_type = (data.get("payment_type") or "Salary").strip()
    pay_mode = (data.get("payment_mode") or "Cash").strip()
    pay_date = data.get("pay_date") or datetime.now().strftime("%Y-%m-%d")
    notes = (data.get("notes") or "").strip()

    conn = get_db()
    emp = conn.execute("SELECT * FROM employees WHERE id = ?", (emp_id,)).fetchone()
    if not emp:
        conn.close()
        return jsonify({"error": "Employee not found"}), 404

    cur = conn.execute(
        """
        INSERT INTO salary_payments (employee_id, salary_month, payment_type, amount, payment_mode, pay_date, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (emp_id, salary_month, pay_type, amount, pay_mode, pay_date, notes),
    )
    sal_id = cur.lastrowid

    # Auto-record in Cashbook (Money Out)
    conn.execute(
        """
        INSERT INTO cashbook (company_id, project, tx_type, category, amount, payment_mode, ref_no, party_name, tx_date, notes, source_ref)
        VALUES (?, ?, 'OUT', ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            emp["company_id"],
            emp["project"] or "Office / Staff",
            f"Staff {pay_type}",
            amount,
            pay_mode,
            salary_month,
            f"{emp['name']} ({emp['designation']})" if emp["designation"] else emp["name"],
            pay_date,
            f"{pay_type} for {salary_month} {notes}".strip(),
            f"SAL-{sal_id}",
        ),
    )

    conn.commit()
    row = conn.execute("SELECT * FROM salary_payments WHERE id = ?", (sal_id,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@app.route("/api/salaries/<int:sal_id>", methods=["DELETE"])
def delete_salary(sal_id):
    conn = get_db()
    conn.execute("DELETE FROM cashbook WHERE source_ref = ?", (f"SAL-{sal_id}",))
    conn.execute("DELETE FROM salary_payments WHERE id = ?", (sal_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


# -------------------- VENDORS & MATERIAL KHATA --------------------
@app.route("/api/vendors", methods=["GET"])
def get_vendors():
    conn = get_db()
    vendors = rows_to_dicts(conn.execute("SELECT * FROM vendors ORDER BY id DESC").fetchall())
    for v in vendors:
        agg = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN tx_type = 'PURCHASE' THEN amount ELSE 0 END), 0) as total_purchased,
                COALESCE(SUM(CASE WHEN tx_type = 'PAYMENT' THEN amount ELSE 0 END), 0) as total_paid,
                COUNT(*) as tx_count
            FROM vendor_transactions WHERE vendor_id = ?
            """,
            (v["id"],),
        ).fetchone()
        v["total_purchased"] = agg["total_purchased"]
        v["total_paid"] = agg["total_paid"]
        v["tx_count"] = agg["tx_count"]
        v["balance_due"] = float(v["opening_balance"] or 0) + agg["total_purchased"] - agg["total_paid"]
    conn.close()
    return jsonify(vendors)


@app.route("/api/vendors", methods=["POST"])
def create_vendor():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Vendor name is required"}), 400
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO vendors (name, category, phone, address, opening_balance, notes) VALUES (?, ?, ?, ?, ?, ?)",
        (
            name,
            (data.get("category") or "General Supplier").strip(),
            (data.get("phone") or "").strip(),
            (data.get("address") or "").strip(),
            float(data.get("opening_balance") or 0),
            (data.get("notes") or "").strip(),
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM vendors WHERE id = ?", (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@app.route("/api/vendors/<int:vid>", methods=["PUT"])
def update_vendor(vid):
    data = request.get_json(force=True)
    conn = get_db()
    ex = conn.execute("SELECT * FROM vendors WHERE id = ?", (vid,)).fetchone()
    if not ex:
        conn.close()
        return jsonify({"error": "Vendor not found"}), 404
    conn.execute(
        "UPDATE vendors SET name=?, category=?, phone=?, address=?, opening_balance=?, notes=? WHERE id=?",
        (
            (data.get("name", ex["name"])).strip(),
            (data.get("category", ex["category"])).strip(),
            (data.get("phone", ex["phone"])).strip(),
            (data.get("address", ex["address"])).strip(),
            float(data.get("opening_balance", ex["opening_balance"])),
            (data.get("notes", ex["notes"])).strip(),
            vid,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM vendors WHERE id = ?", (vid,)).fetchone()
    conn.close()
    return jsonify(dict(row))


@app.route("/api/vendors/<int:vid>", methods=["DELETE"])
def delete_vendor(vid):
    conn = get_db()
    tx_ids = [r["id"] for r in conn.execute("SELECT id FROM vendor_transactions WHERE vendor_id = ?", (vid,)).fetchall()]
    for tid in tx_ids:
        conn.execute("DELETE FROM cashbook WHERE source_ref = ?", (f"VND-{tid}",))
    conn.execute("DELETE FROM vendors WHERE id = ?", (vid,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


@app.route("/api/vendors/<int:vid>/transactions", methods=["GET"])
def get_vendor_transactions(vid):
    cid = get_company_filter()
    conn = get_db()
    vendor = conn.execute("SELECT * FROM vendors WHERE id = ?", (vid,)).fetchone()
    if not vendor:
        conn.close()
        return jsonify({"error": "Vendor not found"}), 404
    sql = """
        SELECT vt.*, COALESCE(c.name, 'General') as company_name
        FROM vendor_transactions vt
        LEFT JOIN companies c ON c.id = vt.company_id
        WHERE vt.vendor_id = ?
    """
    params = [vid]
    if cid:
        sql += " AND vt.company_id = ?"
        params.append(cid)
    sql += " ORDER BY vt.tx_date ASC, vt.id ASC"
    rows = rows_to_dicts(conn.execute(sql, params).fetchall())
    conn.close()

    running = float(vendor["opening_balance"] or 0)
    total_purchased = 0.0
    total_paid = 0.0
    for r in rows:
        amt = float(r["amount"] or 0)
        if r["tx_type"] == "PURCHASE":
            total_purchased += amt
            running += amt
        else:
            total_paid += amt
            running -= amt
        r["running_balance"] = running

    rows.reverse()
    v_dict = dict(vendor)
    v_dict["total_purchased"] = total_purchased
    v_dict["total_paid"] = total_paid
    v_dict["balance_due"] = running
    v_dict["transactions"] = rows
    return jsonify(v_dict)


@app.route("/api/vendors/<int:vid>/transactions", methods=["POST"])
def add_vendor_transaction(vid):
    data = request.get_json(force=True)
    tx_type = (data.get("tx_type") or "PURCHASE").upper()
    if tx_type not in ("PURCHASE", "PAYMENT"):
        return jsonify({"error": "tx_type must be PURCHASE or PAYMENT"}), 400
    qty = float(data.get("qty") or 0)
    rate = float(data.get("rate") or 0)
    amount = float(data.get("amount") or (qty * rate))
    if amount <= 0:
        return jsonify({"error": "Amount must be greater than 0"}), 400

    cid = data.get("company_id")
    company_id = int(cid) if cid and str(cid).isdigit() else None
    project = (data.get("project") or "").strip()
    material_name = (data.get("material_name") or "").strip()
    unit = (data.get("unit") or "").strip()
    payment_mode = (data.get("payment_mode") or ("Credit / Udhaar" if tx_type == "PURCHASE" else "Cash")).strip()
    bill_no = (data.get("bill_no") or "").strip()
    tx_date = data.get("tx_date") or datetime.now().strftime("%Y-%m-%d")
    notes = (data.get("notes") or "").strip()

    conn = get_db()
    vendor = conn.execute("SELECT * FROM vendors WHERE id = ?", (vid,)).fetchone()
    if not vendor:
        conn.close()
        return jsonify({"error": "Vendor not found"}), 404

    cur = conn.execute(
        """
        INSERT INTO vendor_transactions (vendor_id, company_id, project, tx_type, material_name, qty, unit, rate, amount, payment_mode, bill_no, tx_date, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (vid, company_id, project, tx_type, material_name, qty, unit, rate, amount, payment_mode, bill_no, tx_date, notes),
    )
    tx_id = cur.lastrowid

    # Auto-record in Cashbook if Payment is made to vendor
    if tx_type == "PAYMENT":
        conn.execute(
            """
            INSERT INTO cashbook (company_id, project, tx_type, category, amount, payment_mode, ref_no, party_name, tx_date, notes, source_ref)
            VALUES (?, ?, 'OUT', 'Vendor / Material Payment', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                company_id,
                project or "Material / Supplier",
                amount,
                payment_mode,
                bill_no,
                vendor["name"],
                tx_date,
                f"Paid to {vendor['name']} {notes}".strip(),
                f"VND-{tx_id}",
            ),
        )

    conn.commit()
    row = conn.execute("SELECT * FROM vendor_transactions WHERE id = ?", (tx_id,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201


@app.route("/api/vendor-transactions/<int:tx_id>", methods=["DELETE"])
def delete_vendor_transaction(tx_id):
    conn = get_db()
    conn.execute("DELETE FROM cashbook WHERE source_ref = ?", (f"VND-{tx_id}",))
    conn.execute("DELETE FROM vendor_transactions WHERE id = ?", (tx_id,))
    conn.commit()
    conn.close()
    return jsonify({"deleted": True})


# -------------------- EXECUTIVE DASHBOARD & LETTERHEAD --------------------
@app.route("/api/profile", methods=["GET"])
def get_profile():
    conn = get_db()
    rows = conn.execute("SELECT key, value FROM investment_settings WHERE key LIKE 'profile_%'").fetchall()
    conn.close()
    raw = {r["key"]: r["value"] for r in rows}
    return jsonify({
        "business_name": raw.get("profile_business_name", "Khizer Construct360"),
        "tagline": raw.get("profile_tagline", "Civil Contractors, Builders & Infrastructure Works"),
        "phone": raw.get("profile_phone", ""),
        "email": raw.get("profile_email", ""),
        "address": raw.get("profile_address", ""),
        "ntn": raw.get("profile_ntn", ""),
    })


@app.route("/api/profile", methods=["PUT"])
def update_profile():
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    data = request.get_json(force=True)
    conn = get_db()
    for field in ["business_name", "tagline", "phone", "email", "address", "ntn"]:
        if field in data:
            conn.execute(
                "INSERT OR REPLACE INTO investment_settings (key, value) VALUES (?, ?)",
                (f"profile_{field}", str(data[field] or "").strip()),
            )
    conn.commit()
    conn.close()
    return jsonify({"updated": True})


@app.route("/api/dashboard", methods=["GET"])
def get_dashboard():
    scope = get_division_scope()
    cid = get_company_filter()
    conn = get_db()

    # Bills summary
    b_sql = "SELECT COALESCE(SUM(pending_amount),0) as pending, COALESCE(SUM(received_amount),0) as received, COUNT(*) as cnt FROM bills WHERE 1=1"
    b_params = []
    if cid:
        b_sql += " AND company_id = ?"
        b_params.append(cid)
    if scope != "ALL":
        b_sql += " AND category = ?"
        b_params.append(scope)
    bill_agg = conn.execute(b_sql, b_params).fetchone()

    # Cashbook summary
    cb_sql = "SELECT COALESCE(SUM(CASE WHEN tx_type='IN' THEN amount ELSE 0 END),0) as total_in, COALESCE(SUM(CASE WHEN tx_type='OUT' THEN amount ELSE 0 END),0) as total_out FROM cashbook WHERE 1=1"
    cb_params = []
    if cid:
        cb_sql += " AND company_id = ?"
        cb_params.append(cid)
    cb_agg = conn.execute(cb_sql, cb_params).fetchone()

    # Recent cashbook
    rcb_sql = "SELECT * FROM cashbook WHERE 1=1"
    if cid:
        rcb_sql += " AND company_id = ?"
    rcb_sql += " ORDER BY tx_date DESC, id DESC LIMIT 6"
    recent_cb = rows_to_dicts(conn.execute(rcb_sql, cb_params).fetchall())

    # Vendors payable
    vendors = rows_to_dicts(conn.execute("SELECT * FROM vendors").fetchall())
    total_vendor_due = 0.0
    for v in vendors:
        vt = conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN tx_type='PURCHASE' THEN amount ELSE 0 END),0) as pur, COALESCE(SUM(CASE WHEN tx_type='PAYMENT' THEN amount ELSE 0 END),0) as paid FROM vendor_transactions WHERE vendor_id=?",
            (v["id"],),
        ).fetchone()
        total_vendor_due += float(v["opening_balance"] or 0) + vt["pur"] - vt["paid"]

    # Counts
    comp_cnt = conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
    proj_cnt = conn.execute("SELECT COUNT(*) FROM projects" + (" WHERE company_id=?" if cid else ""), ([cid] if cid else [])).fetchone()[0]
    emp_cnt = conn.execute("SELECT COUNT(*) FROM employees WHERE status='Active'" + (" AND company_id=?" if cid else ""), ([cid] if cid else [])).fetchone()[0]

    # Uncleared cheques
    chq_sql = "SELECT COUNT(*) as cnt, COALESCE(SUM(p.amount),0) as amt FROM payments p JOIN bills b ON b.id=p.bill_id WHERE LOWER(p.payment_mode)='cheque' AND p.cleared=0"
    chq_params = []
    if cid:
        chq_sql += " AND b.company_id=?"
        chq_params.append(cid)
    chq_agg = conn.execute(chq_sql, chq_params).fetchone()

    conn.close()
    return jsonify({
        "cash_in": cb_agg["total_in"],
        "cash_out": cb_agg["total_out"],
        "cash_balance": cb_agg["total_in"] - cb_agg["total_out"],
        "receivable": bill_agg["pending"],
        "received": bill_agg["received"],
        "bill_count": bill_agg["cnt"],
        "vendor_payable": total_vendor_due,
        "vendor_count": len(vendors),
        "company_count": comp_cnt,
        "project_count": proj_cnt,
        "active_staff": emp_cnt,
        "uncleared_cheque_count": chq_agg["cnt"],
        "uncleared_cheque_amount": chq_agg["amt"],
        "recent_cashbook": recent_cb,
    })


# -------------------- PROJECT-WISE PROFIT & LOSS (P&L) --------------------
@app.route("/api/project-pnl", methods=["GET"])
def get_project_pnl():
    scope = get_division_scope()
    cid = get_company_filter()
    conn = get_db()

    # Gather all distinct (company_id, project) pairs across projects, bills, cashbook, vendor_transactions
    pairs = {}

    def add_pair(comp_id, comp_name, proj_name):
        p = (proj_name or "").strip()
        if not p:
            return
        key = (comp_id or 0, p.lower())
        if key not in pairs:
            pairs[key] = {
                "company_id": comp_id or 0,
                "company_name": comp_name or "General / Office",
                "project": p,
                "ipc_received": 0.0,
                "ipc_pending": 0.0,
                "other_in": 0.0,
                "material_cost": 0.0,
                "salary_cost": 0.0,
                "site_expenses": 0.0,
            }

    comp_map = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM companies").fetchall()}

    for r in conn.execute("SELECT company_id, name FROM projects" + (" WHERE company_id=?" if cid else ""), ([cid] if cid else [])).fetchall():
        add_pair(r["company_id"], comp_map.get(r["company_id"], "General"), r["name"])

    b_sql = "SELECT company_id, project, received_amount, pending_amount, category FROM bills WHERE 1=1"
    b_params = []
    if cid:
        b_sql += " AND company_id=?"
        b_params.append(cid)
    if scope != "ALL":
        b_sql += " AND category=?"
        b_params.append(scope)
    for b in conn.execute(b_sql, b_params).fetchall():
        add_pair(b["company_id"], comp_map.get(b["company_id"], "General"), b["project"])
        key = (b["company_id"] or 0, b["project"].strip().lower())
        pairs[key]["ipc_received"] += float(b["received_amount"] or 0)
        pairs[key]["ipc_pending"] += float(b["pending_amount"] or 0)

    vt_sql = "SELECT company_id, project, amount FROM vendor_transactions WHERE tx_type='PURCHASE'" + (" AND company_id=?" if cid else "")
    for vt in conn.execute(vt_sql, ([cid] if cid else [])).fetchall():
        if not (vt["project"] or "").strip():
            continue
        add_pair(vt["company_id"], comp_map.get(vt["company_id"], "General"), vt["project"])
        key = (vt["company_id"] or 0, vt["project"].strip().lower())
        pairs[key]["material_cost"] += float(vt["amount"] or 0)

    cb_sql = "SELECT company_id, project, tx_type, amount, source_ref FROM cashbook WHERE 1=1" + (" AND company_id=?" if cid else "")
    for cb in conn.execute(cb_sql, ([cid] if cid else [])).fetchall():
        if not (cb["project"] or "").strip():
            continue
        add_pair(cb["company_id"], comp_map.get(cb["company_id"], "General"), cb["project"])
        key = (cb["company_id"] or 0, cb["project"].strip().lower())
        amt = float(cb["amount"] or 0)
        src = cb["source_ref"] or ""
        if cb["tx_type"] == "IN" and not src.startswith("PAY-"):
            pairs[key]["other_in"] += amt
        elif cb["tx_type"] == "OUT":
            if src.startswith("SAL-"):
                pairs[key]["salary_cost"] += amt
            elif not src.startswith("VND-"):
                pairs[key]["site_expenses"] += amt

    conn.close()

    rows = []
    tot_in = tot_cost = tot_profit = 0.0
    for item in pairs.values():
        total_income = item["ipc_received"] + item["other_in"]
        total_cost = item["material_cost"] + item["salary_cost"] + item["site_expenses"]
        net_profit = total_income - total_cost
        margin = round((net_profit / total_income) * 100.0, 1) if total_income > 0 else 0.0
        item["total_income"] = total_income
        item["total_cost"] = total_cost
        item["net_profit"] = net_profit
        item["margin_pct"] = margin
        rows.append(item)
        tot_in += total_income
        tot_cost += total_cost
        tot_profit += net_profit

    rows.sort(key=lambda x: x["net_profit"], reverse=True)
    return jsonify({
        "projects": rows,
        "summary": {
            "total_income": tot_in,
            "total_cost": tot_cost,
            "net_profit": tot_profit,
            "margin_pct": round((tot_profit / tot_in) * 100.0, 1) if tot_in > 0 else 0.0,
        },
    })


# -------------------- ANALYTICS --------------------
@app.route("/api/analytics", methods=["GET"])
def get_analytics():
    scope = get_division_scope()
    cid = get_company_filter()
    conn = get_db()
    sql = "SELECT * FROM bills WHERE 1=1"
    params = []
    if cid:
        sql += " AND company_id = ?"
        params.append(cid)
    if scope != "ALL":
        sql += " AND category = ?"
        params.append(scope)
    bills = rows_to_dicts(conn.execute(sql, params).fetchall())
    cheque_sql = (
        "SELECT COUNT(*) as total_cnt, COALESCE(SUM(p.amount), 0) as total_amt, "
        "COALESCE(SUM(CASE WHEN p.cleared = 0 THEN 1 ELSE 0 END), 0) as pending_cnt, "
        "COALESCE(SUM(CASE WHEN p.cleared = 0 THEN p.amount ELSE 0 END), 0) as pending_amt "
        "FROM payments p JOIN bills b ON b.id = p.bill_id WHERE LOWER(p.payment_mode) = 'cheque'"
    )
    cheque_params = []
    if cid:
        cheque_sql += " AND b.company_id = ?"
        cheque_params.append(cid)
    if scope != "ALL":
        cheque_sql += " AND b.category = ?"
        cheque_params.append(scope)
    cheques = conn.execute(cheque_sql, cheque_params).fetchone()
    conn.close()

    monthly = {}
    by_division = {}
    by_project = {}

    for b in bills:
        month = (b["ipc_date"] or "")[:7] or "Unknown"
        if month not in monthly:
            monthly[month] = {"billed": 0.0, "received": 0.0, "pending": 0.0}
        pending = float(b["pending_amount"] or 0)
        received = float(b["received_amount"] or 0)
        billed = pending + received
        monthly[month]["billed"] += billed
        monthly[month]["received"] += received
        monthly[month]["pending"] += pending

        div = b["category"]
        if div not in by_division:
            by_division[div] = {"billed": 0.0, "received": 0.0, "pending": 0.0, "count": 0}
        by_division[div]["billed"] += billed
        by_division[div]["received"] += received
        by_division[div]["pending"] += pending
        by_division[div]["count"] += 1

        proj = f"{div} :: {b['project']}"
        if proj not in by_project:
            by_project[proj] = {"division": div, "project": b["project"], "billed": 0.0, "received": 0.0, "pending": 0.0, "count": 0}
        by_project[proj]["billed"] += billed
        by_project[proj]["received"] += received
        by_project[proj]["pending"] += pending
        by_project[proj]["count"] += 1

    sorted_months = sorted([k for k in monthly.keys() if k != "Unknown"])
    monthly_series = [{"month": m, **monthly[m]} for m in sorted_months]

    top_pending_projects = sorted(
        [v for v in by_project.values() if v["pending"] > 0],
        key=lambda x: x["pending"],
        reverse=True,
    )[:10]

    return jsonify({
        "monthly": monthly_series,
        "by_division": by_division,
        "top_pending_projects": top_pending_projects,
        "cheque_summary": dict(cheques),
    })


# -------------------- EXPORT / IMPORT / BACKUP --------------------
@app.route("/api/export/xlsx", methods=["GET"])
def export_xlsx():
    conn = get_db()
    bills = rows_to_dicts(conn.execute("SELECT * FROM bills ORDER BY category, ipc_date").fetchall())
    boq_sheets = rows_to_dicts(conn.execute("SELECT * FROM boq_sheets").fetchall())
    investments = rows_to_dicts(conn.execute("SELECT * FROM investments").fetchall())
    deals = rows_to_dicts(conn.execute("SELECT * FROM deals").fetchall())

    wb = openpyxl.Workbook()
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    # Sheet 1: IPC & Billing Ledger
    ws = wb.active
    ws.title = "IPC Billing Ledger"
    headers = ["ID", "Sr#", "Division", "Project", "IPC #", "IPC Date", "Status", "Cheque / Ref", "Cheque / Rcvd Date", "Pending Amount", "Received Amount", "Notes"]
    ws.append(headers)
    for col in range(1, len(headers) + 1):
        c = ws.cell(1, col)
        c.fill = header_fill
        c.font = header_font
    for b in bills:
        ws.append([b["id"], b["sr"], b["category"], b["project"], b["ipc"], b["ipc_date"], b["status"], b["cheq_no"], b["cheq_date"], b["pending_amount"], b["received_amount"], b["notes"]])

    # Sheet 2: BOQ Extra Work
    ws_boq = wb.create_sheet("BOQ Extra Work")
    ws_boq.append(["Sheet Title", "Project", "Item#", "Description", "L", "W", "H", "Qty", "Unit", "Rate", "Amount"])
    for col in range(1, 12):
        ws_boq.cell(1, col).fill = header_fill
        ws_boq.cell(1, col).font = header_font
    for s in boq_sheets:
        items = rows_to_dicts(conn.execute("SELECT * FROM boq_items WHERE sheet_id = ? ORDER BY sort_order", (s["id"],)).fetchall())
        for it in items:
            ws_boq.append([s["title"], s["project"], it["item_no"], it["description"], it["length"], it["width"], it["height"], it["qty"], it["unit"], it["rate"], it["amount"]])

    # Sheet 3: Investments
    ws_inv = wb.create_sheet("Investments")
    ws_inv.append(["Sr#", "Contract", "Details", "Plot No", "Amount", "Received Amount", "Status", "Notes"])
    for col in range(1, 9):
        ws_inv.cell(1, col).fill = header_fill
        ws_inv.cell(1, col).font = header_font
    for inv in investments:
        ws_inv.append([inv["sr"], inv["contract_name"], inv["details"], inv["plot_no"], inv["amount"], inv["received_amount"], inv["status"], inv["notes"]])

    # Sheet 4: Deals
    ws_deal = wb.create_sheet("Deals")
    ws_deal.append(["Deal Title", "Total Deal", "Sr#", "Cheque/Mode", "Amount", "Date", "Type", "Notes"])
    for col in range(1, 9):
        ws_deal.cell(1, col).fill = header_fill
        ws_deal.cell(1, col).font = header_font
    for d in deals:
        txs = rows_to_dicts(conn.execute("SELECT * FROM deal_transactions WHERE deal_id = ?", (d["id"],)).fetchall())
        for t in txs:
            ws_deal.append([d["title"], d["total_deal"], t["sr"], t["cheq_no"], t["amount"], t["tx_date"], t["tx_type"], t["notes"]])

    # Sheet 5: Cashbook (In / Out)
    ws_cb = wb.create_sheet("Cashbook In-Out")
    ws_cb.append(["Date", "Type", "Category", "Party / Source", "Project", "Mode", "Ref No", "Amount (PKR)", "Notes"])
    for col in range(1, 10):
        ws_cb.cell(1, col).fill = header_fill
        ws_cb.cell(1, col).font = header_font
    for cb in conn.execute("SELECT * FROM cashbook ORDER BY tx_date ASC, id ASC").fetchall():
        ws_cb.append([cb["tx_date"], cb["tx_type"], cb["category"], cb["party_name"], cb["project"], cb["payment_mode"], cb["ref_no"], cb["amount"], cb["notes"]])

    # Sheet 6: Employees & Salaries
    ws_sal = wb.create_sheet("Salaries & Payroll")
    ws_sal.append(["Employee", "Designation", "Month", "Type", "Pay Date", "Mode", "Amount (PKR)", "Notes"])
    for col in range(1, 9):
        ws_sal.cell(1, col).fill = header_fill
        ws_sal.cell(1, col).font = header_font
    for sp in conn.execute("SELECT s.*, e.name, e.designation FROM salary_payments s JOIN employees e ON e.id = s.employee_id ORDER BY s.pay_date DESC").fetchall():
        ws_sal.append([sp["name"], sp["designation"], sp["salary_month"], sp["payment_type"], sp["pay_date"], sp["payment_mode"], sp["amount"], sp["notes"]])

    # Sheet 7: Vendors & Material Khata
    ws_vnd = wb.create_sheet("Vendors & Material")
    ws_vnd.append(["Vendor", "Date", "Type", "Material", "Qty", "Unit", "Rate", "Project", "Mode", "Bill/Ref#", "Amount (PKR)", "Notes"])
    for col in range(1, 13):
        ws_vnd.cell(1, col).fill = header_fill
        ws_vnd.cell(1, col).font = header_font
    for vt in conn.execute("SELECT vt.*, v.name as vendor_name FROM vendor_transactions vt JOIN vendors v ON v.id = vt.vendor_id ORDER BY vt.tx_date DESC, vt.id DESC").fetchall():
        ws_vnd.append([vt["vendor_name"], vt["tx_date"], vt["tx_type"], vt["material_name"], vt["qty"], vt["unit"], vt["rate"], vt["project"], vt["payment_mode"], vt["bill_no"], vt["amount"], vt["notes"]])

    conn.close()
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"Khizer_Construct360_Full_Export_{datetime.now().strftime('%Y%m%d')}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/api/export/json", methods=["GET"])
def export_json_backup():
    conn = get_db()
    tables = ["companies", "projects", "divisions", "bills", "payments", "boq_sheets", "boq_items", "investments", "investment_settings", "deals", "deal_transactions", "cashbook", "employees", "salary_payments", "vendors", "vendor_transactions"]
    backup = {"exported_at": datetime.now().isoformat(), "data": {}}
    for t in tables:
        backup["data"][t] = rows_to_dicts(conn.execute(f"SELECT * FROM {t}").fetchall())
    conn.close()
    buf = io.BytesIO(json.dumps(backup, indent=2).encode("utf-8"))
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"Lahab_Backup_{datetime.now().strftime('%Y%m%d_%H%M')}.json",
        mimetype="application/json",
    )


@app.route("/api/import/json", methods=["POST"])
def import_json_backup():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
    raw = json.load(request.files["file"])
    data = raw.get("data") or raw
    conn = get_db()
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.executescript("""
            DELETE FROM vendor_transactions;
            DELETE FROM vendors;
            DELETE FROM salary_payments;
            DELETE FROM employees;
            DELETE FROM cashbook;
            DELETE FROM deal_transactions;
            DELETE FROM deals;
            DELETE FROM investment_settings;
            DELETE FROM investments;
            DELETE FROM boq_items;
            DELETE FROM boq_sheets;
            DELETE FROM payments;
            DELETE FROM bills;
            DELETE FROM projects;
            DELETE FROM divisions;
            DELETE FROM companies;
        """)
        for c in data.get("companies", []):
            conn.execute(
                "INSERT INTO companies (id, name, short_code, contact_person, phone, address, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (c["id"], c["name"], c.get("short_code", ""), c.get("contact_person", ""), c.get("phone", ""), c.get("address", ""), c.get("notes", "")),
            )
        for p in data.get("projects", []):
            conn.execute(
                "INSERT INTO projects (id, company_id, name, division, contract_value, status, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (p["id"], p["company_id"], p["name"], p.get("division", ""), p.get("contract_value", 0), p.get("status", "Active"), p.get("notes", "")),
            )
        for d in data.get("divisions", []):
            conn.execute(
                "INSERT INTO divisions (id, name, short_code, description, company_id) VALUES (?, ?, ?, ?, ?)",
                (d["id"], d["name"], d.get("short_code", ""), d.get("description", ""), d.get("company_id", 1)),
            )
        for b in data.get("bills", []):
            conn.execute(
                "INSERT INTO bills (id, sr, company_id, category, project, ipc, ipc_date, billed_amount, pending_amount, received_amount, status, cheq_no, cheq_date, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (b["id"], b.get("sr", ""), b.get("company_id", 1), b["category"], b["project"], b.get("ipc", ""), b.get("ipc_date", ""), b.get("billed_amount", 0), b.get("pending_amount", 0), b.get("received_amount", 0), b.get("status", "Pending"), b.get("cheq_no", ""), b.get("cheq_date", ""), b.get("notes", "")),
            )
        for p in data.get("payments", []):
            conn.execute(
                "INSERT INTO payments (id, bill_id, amount, payment_mode, cheq_no, payment_date, cleared, cleared_date, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (p["id"], p["bill_id"], p["amount"], p.get("payment_mode", "Online"), p.get("cheq_no", ""), p.get("payment_date", ""), p.get("cleared", 1), p.get("cleared_date", ""), p.get("notes", "")),
            )
        for s in data.get("boq_sheets", []):
            conn.execute(
                "INSERT INTO boq_sheets (id, company_id, title, project, division, sheet_date, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (s["id"], s.get("company_id", 1), s["title"], s.get("project", ""), s.get("division", ""), s.get("sheet_date", ""), s.get("notes", "")),
            )
        for it in data.get("boq_items", []):
            conn.execute(
                "INSERT INTO boq_items (id, sheet_id, sort_order, description, item_no, length, width, height, qty, unit, rate, amount) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (it["id"], it["sheet_id"], it.get("sort_order", 0), it["description"], it.get("item_no", ""), it.get("length", 0), it.get("width", 0), it.get("height", 0), it.get("qty", 0), it.get("unit", ""), it.get("rate", 0), it.get("amount", 0)),
            )
        for inv in data.get("investments", []):
            conn.execute(
                "INSERT INTO investments (id, company_id, sr, contract_name, details, plot_no, amount, received_amount, status, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (inv["id"], inv.get("company_id", 1), inv.get("sr", ""), inv.get("contract_name", ""), inv["details"], inv.get("plot_no", ""), inv.get("amount", 0), inv.get("received_amount", 0), inv.get("status", "Pending"), inv.get("notes", "")),
            )
        for st in data.get("investment_settings", []):
            conn.execute("INSERT INTO investment_settings (key, value) VALUES (?, ?)", (st["key"], st["value"]))
        for dl in data.get("deals", []):
            conn.execute(
                "INSERT INTO deals (id, company_id, title, total_deal, notes) VALUES (?, ?, ?, ?, ?)",
                (dl["id"], dl.get("company_id", 1), dl["title"], dl.get("total_deal", 0), dl.get("notes", "")),
            )
        for tx in data.get("deal_transactions", []):
            conn.execute(
                "INSERT INTO deal_transactions (id, deal_id, sr, cheq_no, amount, tx_date, tx_type, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (tx["id"], tx["deal_id"], tx.get("sr", ""), tx.get("cheq_no", ""), tx.get("amount", 0), tx.get("tx_date", ""), tx.get("tx_type", "Bill"), tx.get("notes", "")),
            )
        for cb in data.get("cashbook", []):
            conn.execute(
                "INSERT INTO cashbook (id, company_id, project, tx_type, category, amount, payment_mode, ref_no, party_name, tx_date, notes, source_ref) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (cb["id"], cb.get("company_id"), cb.get("project", ""), cb["tx_type"], cb.get("category", "General"), cb["amount"], cb.get("payment_mode", "Cash"), cb.get("ref_no", ""), cb.get("party_name", ""), cb.get("tx_date", ""), cb.get("notes", ""), cb.get("source_ref", "")),
            )
        for emp in data.get("employees", []):
            conn.execute(
                "INSERT INTO employees (id, company_id, name, designation, phone, cnic, monthly_salary, project, join_date, status, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (emp["id"], emp.get("company_id"), emp["name"], emp.get("designation", ""), emp.get("phone", ""), emp.get("cnic", ""), emp.get("monthly_salary", 0), emp.get("project", ""), emp.get("join_date", ""), emp.get("status", "Active"), emp.get("notes", "")),
            )
        for sp in data.get("salary_payments", []):
            conn.execute(
                "INSERT INTO salary_payments (id, employee_id, salary_month, payment_type, amount, payment_mode, pay_date, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (sp["id"], sp["employee_id"], sp["salary_month"], sp.get("payment_type", "Salary"), sp["amount"], sp.get("payment_mode", "Cash"), sp.get("pay_date", ""), sp.get("notes", "")),
            )
        for v in data.get("vendors", []):
            conn.execute(
                "INSERT INTO vendors (id, name, category, phone, address, opening_balance, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (v["id"], v["name"], v.get("category", "General Supplier"), v.get("phone", ""), v.get("address", ""), v.get("opening_balance", 0), v.get("notes", "")),
            )
        for vt in data.get("vendor_transactions", []):
            conn.execute(
                "INSERT INTO vendor_transactions (id, vendor_id, company_id, project, tx_type, material_name, qty, unit, rate, amount, payment_mode, bill_no, tx_date, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (vt["id"], vt["vendor_id"], vt.get("company_id"), vt.get("project", ""), vt["tx_type"], vt.get("material_name", ""), vt.get("qty", 0), vt.get("unit", ""), vt.get("rate", 0), vt["amount"], vt.get("payment_mode", "Credit / Udhaar"), vt.get("bill_no", ""), vt.get("tx_date", ""), vt.get("notes", "")),
            )
        conn.execute("PRAGMA foreign_keys = ON")
        conn.commit()
        return jsonify({
            "restored": True,
            "companies": len(data.get("companies", [])),
            "bills": len(data.get("bills", [])),
            "cashbook": len(data.get("cashbook", [])),
            "vendors": len(data.get("vendors", [])),
        })
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 400
    finally:
        conn.close()


@app.route("/api/clear-all-data", methods=["POST"])
def clear_all_data():
    if session.get("role") != "admin":
        return jsonify({"error": "Admin access required"}), 403
    conn = get_db()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.executescript("""
        DELETE FROM vendor_transactions;
        DELETE FROM vendors;
        DELETE FROM salary_payments;
        DELETE FROM employees;
        DELETE FROM cashbook;
        DELETE FROM deal_transactions;
        DELETE FROM deals;
        DELETE FROM investment_settings;
        DELETE FROM investments;
        DELETE FROM boq_items;
        DELETE FROM boq_sheets;
        DELETE FROM payments;
        DELETE FROM bills;
        DELETE FROM projects;
        DELETE FROM divisions;
        DELETE FROM companies;
    """)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.commit()
    conn.close()
    return jsonify({"cleared": True})


@app.route("/api/export/xlsx-template", methods=["GET"])
def export_xlsx_template():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "IPC Billing Ledger"
    headers = ["Sr#", "Division", "Project", "IPC #", "IPC Date", "Status", "Cheque / Ref", "Cheque / Rcvd Date", "Pending Amount", "Received Amount", "Notes"]
    ws.append(headers)
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col in range(1, len(headers) + 1):
        ws.cell(1, col).fill = header_fill
        ws.cell(1, col).font = header_font
    ws.append([1, "Phase 1", "Plot 400/28", "1", "2026-12-02", "Pending", "", "", 150000, 0, "Sample row - replace with your data"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name="Contractor_Billing_Import_Template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/api/import/xlsx", methods=["POST"])
def import_xlsx_bills():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
    company_id = request.form.get("company_id", "").strip()
    target_company_id = int(company_id) if company_id.isdigit() else None
    override_project = (request.form.get("project_name") or "").strip()

    wb = openpyxl.load_workbook(request.files["file"], data_only=True)
    ws = wb["IPC Billing Ledger"] if "IPC Billing Ledger" in wb.sheetnames else wb.active

    # Auto-detect header row in first 10 rows
    header_row = 1
    col_map = {}
    for r in range(1, min(11, ws.max_row + 1)):
        row_vals = [str(ws.cell(r, c).value or "").strip().lower() for c in range(1, ws.max_column + 1)]
        if any(h in row_vals for h in ("project", "ipc #", "ipc", "pending amount", "amount", "received", "received amount")):
            header_row = r
            col_map = {h: idx + 1 for idx, h in enumerate(row_vals) if h}
            break

    def find_col(*aliases):
        for a in aliases:
            if a in col_map:
                return col_map[a]
        return None

    c_id = find_col("id")
    c_sr = find_col("sr#", "sr", "sr #")
    c_div = find_col("division", "phase", "category")
    c_proj = find_col("project", "plot", "site")
    c_ipc = find_col("ipc #", "ipc", "ipc no")
    c_date = find_col("ipc date", "date")
    c_status = find_col("status")
    c_cheq = find_col("cheque / ref", "cheq no", "cheque no", "cheque")
    c_cdate = find_col("cheque / rcvd date", "cheq date", "cheque date", "rcvd date")
    c_pend = find_col("pending amount", "amount (pending)", "amount", "pending")
    c_rcvd = find_col("received amount", "received")
    c_notes = find_col("notes", "remarks", "remarks / cheq ref")

    conn = get_db()
    if not target_company_id:
        first_comp = conn.execute("SELECT id, name FROM companies ORDER BY id ASC LIMIT 1").fetchone()
        if not first_comp:
            cur = conn.execute("INSERT INTO companies (name, short_code) VALUES (?, ?)", ("Default Company", "DEF"))
            target_company_id = cur.lastrowid
        else:
            target_company_id = first_comp["id"]

    comp_row = conn.execute("SELECT name FROM companies WHERE id = ?", (target_company_id,)).fetchone()
    comp_name = comp_row["name"] if comp_row else "General"

    imported = 0
    for r in range(header_row + 1, ws.max_row + 1):
        proj_val = override_project or (ws.cell(r, c_proj).value if c_proj else None)
        if not proj_val:
            continue
        proj_str = str(proj_val).strip()
        if proj_str.lower() in ("total", "grand total"):
            continue

        bill_id = str(ws.cell(r, c_id).value if c_id and ws.cell(r, c_id).value else f"IMP-{int(datetime.now().timestamp()*1000)}-{r}")
        div = str(ws.cell(r, c_div).value if c_div and ws.cell(r, c_div).value else comp_name).strip()
        conn.execute("INSERT OR IGNORE INTO divisions (name, short_code, company_id) VALUES (?, ?, ?)", (div, div[:3].upper(), target_company_id))
        conn.execute("INSERT OR IGNORE INTO projects (company_id, name, division) VALUES (?, ?, ?)", (target_company_id, proj_str, div))

        sr = str(ws.cell(r, c_sr).value or "") if c_sr else ""
        ipc = str(ws.cell(r, c_ipc).value or "") if c_ipc else ""
        ipc_date = str(ws.cell(r, c_date).value or "")[:10] if c_date else ""
        cheq_no = str(ws.cell(r, c_cheq).value or "") if c_cheq else ""
        cheq_date = str(ws.cell(r, c_cdate).value or "")[:10] if c_cdate else ""
        pending = float(ws.cell(r, c_pend).value or 0) if c_pend else 0.0
        received = float(ws.cell(r, c_rcvd).value or 0) if c_rcvd else 0.0
        raw_status = str(ws.cell(r, c_status).value or "") if c_status else ""
        status = raw_status if raw_status in ("Pending", "Partial", "Cheque Issued", "Received") else (
            "Received" if received > 0 and pending == 0 else ("Cheque Issued" if "cheq" in raw_status.lower() else "Pending")
        )
        notes = str(ws.cell(r, c_notes).value or "") if c_notes else ""

        conn.execute(
            """
            INSERT OR REPLACE INTO bills (id, sr, company_id, category, project, ipc, ipc_date, billed_amount, pending_amount, received_amount, status, cheq_no, cheq_date, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (bill_id, sr, target_company_id, div, proj_str, ipc, ipc_date, pending + received, pending, received, status, cheq_no, cheq_date, notes),
        )
        imported += 1
    conn.commit()
    conn.close()
    return jsonify({"imported": imported, "company_id": target_company_id})


@app.route("/api/reset-seed", methods=["POST"])
def reset_seed():
    res = seed_all(force=True)
    return jsonify(res)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    print(f"Starting Khizer Construct360 on http://127.0.0.1:{port}")
    from waitress import serve
    serve(app, host="0.0.0.0", port=port)
