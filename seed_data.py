import json
import os
import re
from datetime import datetime
import openpyxl
from db import get_db, init_db

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _fmt_date(val):
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d")
    s = str(val).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    return s


def seed_all(force=False):
    init_db()
    conn = get_db()

    existing_bills = conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0]
    if existing_bills > 0 and not force:
        conn.close()
        return {"seeded": False, "message": "Database already contains data."}

    if force:
        conn.executescript("""
            DELETE FROM payments;
            DELETE FROM bills;
            DELETE FROM boq_items;
            DELETE FROM boq_sheets;
            DELETE FROM investments;
            DELETE FROM investment_settings;
            DELETE FROM deal_transactions;
            DELETE FROM deals;
        """)

    # 1. Import INITIAL_DATA from lahab-construction-billing-software.html
    html_path = os.path.join(BASE_DIR, "lahab-construction-billing-software.html")
    bills_count = 0
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            content = f.read()
        m = re.search(r"const INITIAL_DATA = (\[.*?\]);", content, re.DOTALL)
        if m:
            items = json.loads(m.group(1))
            for item in items:
                pending = float(item.get("pendingAmount") or 0)
                received = float(item.get("receivedAmount") or 0)
                billed = pending + received
                status = item.get("status") or "Pending"
                cheq_no = item.get("cheqNo") or ""
                cheq_date = item.get("cheqDate") or ""
                raw_status = item.get("rawStatus") or ""

                conn.execute(
                    """
                    INSERT OR REPLACE INTO bills
                    (id, sr, category, project, ipc, ipc_date, billed_amount, pending_amount, received_amount, status, cheq_no, cheq_date, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["id"],
                        str(item.get("sr") or ""),
                        item.get("category") or "Lahab Construction (EV)",
                        item.get("project") or "",
                        str(item.get("ipc") or ""),
                        item.get("ipcDate") or "",
                        billed,
                        pending,
                        received,
                        status,
                        cheq_no,
                        cheq_date,
                        item.get("notes") or "",
                    ),
                )
                bills_count += 1

                # Create initial payment record if received > 0
                if received > 0:
                    raw_lower = (raw_status + " " + cheq_no).lower()
                    if status == "Cheque Issued" or (cheq_no and "online" not in raw_lower and "cash" not in raw_lower):
                        mode = "Cheque"
                    elif "cash" in raw_lower:
                        mode = "Cash"
                    else:
                        mode = "Online"

                    cleared = 0 if status == "Cheque Issued" else 1
                    conn.execute(
                        """
                        INSERT INTO payments (bill_id, amount, payment_mode, cheq_no, payment_date, cleared, cleared_date, notes)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            item["id"],
                            received,
                            mode,
                            cheq_no or raw_status,
                            cheq_date,
                            cleared,
                            cheq_date if cleared else "",
                            "Imported from ledger",
                        ),
                    )

    # 2. Import extra sheets from pending bills detail.xlsx
    xlsx_path = os.path.join(BASE_DIR, "pending bills detail.xlsx")
    boq_count = 0
    inv_count = 0
    deal_tx_count = 0

    if os.path.exists(xlsx_path):
        wb = openpyxl.load_workbook(xlsx_path, data_only=True)

        # 2a. EXTRA WORK 24-56
        if "EXTRA WORK 24-56" in wb.sheetnames:
            ws = wb["EXTRA WORK 24-56"]
            cur = conn.execute(
                """
                INSERT INTO boq_sheets (title, project, division, sheet_date, notes)
                VALUES (?, ?, ?, ?, ?)
                """,
                ("EXTRA WORK 24-56", "24/56", "Lahab Construction (EV)", "2026-06-22", "Imported from pending bills detail.xlsx"),
            )
            sheet_id = cur.lastrowid
            order = 1
            for r in range(5, ws.max_row + 1):
                desc = ws.cell(r, 1).value
                if not desc or str(desc).strip().lower().startswith("total"):
                    continue
                item_no = ws.cell(r, 2).value
                length = float(ws.cell(r, 3).value or 0)
                width = float(ws.cell(r, 4).value or 0)
                height = float(ws.cell(r, 5).value or 0)
                qty = float(ws.cell(r, 6).value or 0)
                unit = str(ws.cell(r, 7).value or "").strip()
                rate = float(ws.cell(r, 8).value or 0)
                amount = float(ws.cell(r, 9).value or 0)
                conn.execute(
                    """
                    INSERT INTO boq_items (sheet_id, sort_order, description, item_no, length, width, height, qty, unit, rate, amount)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (sheet_id, order, str(desc).strip(), str(item_no or ""), length, width, height, qty, unit, rate, amount),
                )
                order += 1
                boq_count += 1

        # 2b. investment detail
        if "investment detail" in wb.sheetnames:
            ws = wb["investment detail"]
            for r in range(6, 39):
                sr = ws.cell(r, 2).value
                details = ws.cell(r, 3).value
                if not details:
                    continue
                plot_raw = ws.cell(r, 4).value
                plot_no = str(int(plot_raw)) if isinstance(plot_raw, float) and plot_raw.is_integer() else str(plot_raw or "")
                amount = float(ws.cell(r, 5).value or 0)
                raw_st = str(ws.cell(r, 6).value or "").strip()
                st_lower = raw_st.lower()

                if "39600" in st_lower:
                    rec_amt = 39600.0
                    status = "Partial"
                elif "rcvd" in st_lower or "received" in st_lower:
                    rec_amt = amount
                    status = "Received"
                else:
                    rec_amt = 0.0
                    status = "Pending"

                conn.execute(
                    """
                    INSERT INTO investments (sr, contract_name, details, plot_no, amount, received_amount, status, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(int(sr)) if isinstance(sr, float) and sr.is_integer() else str(sr or ""),
                        "Safari Homes",
                        str(details).strip(),
                        plot_no,
                        amount,
                        rec_amt,
                        status,
                        raw_st,
                    ),
                )
                inv_count += 1

            # Summary settings from rows 40-45
            settings = {
                "speed_money": "22000",
                "profit_percent": "5",
                "younas_amount": "575000",
            }
            for k, v in settings.items():
                conn.execute("INSERT OR REPLACE INTO investment_settings (key, value) VALUES (?, ?)", (k, v))

        # 2c. 4million deal
        if "4million deal" in wb.sheetnames:
            ws = wb["4million deal"]
            total_deal = float(ws.cell(4, 3).value or 4000000)
            cur = conn.execute(
                "INSERT INTO deals (title, total_deal, notes) VALUES (?, ?, ?)",
                ("4 Million Deal", total_deal, "Imported from pending bills detail.xlsx"),
            )
            deal_id = cur.lastrowid
            for r in range(8, ws.max_row + 1):
                sr = ws.cell(r, 1).value
                cheq_no = ws.cell(r, 2).value
                amount = ws.cell(r, 3).value
                tx_date = _fmt_date(ws.cell(r, 4).value)
                tx_type = str(ws.cell(r, 5).value or "Bill").strip()
                notes = str(ws.cell(r, 6).value or "").strip()
                if amount is None and cheq_no is None:
                    continue
                cheq_str = str(int(cheq_no)) if isinstance(cheq_no, float) and cheq_no.is_integer() else str(cheq_no or "")
                sr_str = str(int(sr)) if isinstance(sr, float) and sr.is_integer() else str(sr or "")
                conn.execute(
                    """
                    INSERT INTO deal_transactions (deal_id, sr, cheq_no, amount, tx_date, tx_type, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (deal_id, sr_str, cheq_str, float(amount or 0), tx_date, tx_type, notes),
                )
                deal_tx_count += 1

    conn.commit()
    conn.close()
    return {
        "seeded": True,
        "bills": bills_count,
        "boq_items": boq_count,
        "investments": inv_count,
        "deal_transactions": deal_tx_count,
    }


if __name__ == "__main__":
    res = seed_all(force=False)
    print("Seed result:", res)
