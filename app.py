import os
import re
import sqlite3
import json
import time
import threading
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
import io
import csv
import urllib.parse
import urllib.request

from flask import Flask, request, jsonify, send_from_directory, send_file, Response
import jwt
import qrcode
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "slg_store.db")
STATIC_DIR = os.path.join(BASE_DIR, "static")

# Company Constants (Updated Brand: SLG ECO PLATES, slgeco.com, 3 Priority Phones, Company Gmail, Advance UPI)
SITE_DOMAIN = "slgeco.com"
SITE_URL = "https://slgeco.com"
COMPANY_NAME = "SRI LAKSHMI GANAPATHI - ECO PLATES MANUFACTURERS"
COMPANY_SHORT = "SLG - Eco Plates"
COMPANY_TAGLINE = "Sustainable. Natural. Pure."
COMPANY_ADDRESS = "8-176, Block 3, Sunkaravaari Thota, Madhepalli Road, Eluru, Eluru District, Andhra Pradesh 534001"
PRIMARY_PHONE = "9849052800"
SECONDARY_PHONE = "8309729149"
THIRD_PHONE = "9642677869"
COMPANY_PHONES_STR = "9849052800, 8309729149, 9642677869"
COMPANY_EMAIL = "Slgmanufacturers@gmail.com"
ADVANCE_UPI_ID = "9849052800-2@ybl"
ELURU_PINCODES = {"534001", "534002", "534003", "534004", "534005", "534006", "534007"}

def is_eluru_location(city: str = "", pincode: str = "", address: str = "") -> bool:
    """COD is strictly allowed only for Eluru city / Eluru pincodes (534001-534007)."""
    c = (city or "").strip().lower()
    pc = (pincode or "").strip()
    addr = (address or "").strip().lower()
    if c:
        return bool(re.search(r"\beluru\b", c)) or pc in ELURU_PINCODES
    # Saved address fallback: extract explicit city segment (", <city>, <state>, India - <pin>")
    if pc and pc in ELURU_PINCODES:
        return True
    pin_match = re.search(r"\b(53400[1-7])\b", addr)
    if pin_match:
        return True
    parts = [p.strip() for p in addr.split(",")]
    for part in parts:
        if re.fullmatch(r"eluru(\s+(city|town|district))?", part):
            return True
    return False

# Auto-initialize & auto-migrate database schema, owner credentials, 50-pc packs, and 54-item catalog
def ensure_db():
    try:
        import init_db
        if not os.path.exists(DB_PATH) or os.path.getsize(DB_PATH) == 0:
            init_db.init_database()
            return
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        # 1. Ensure customer_email column exists on orders table
        cur.execute("PRAGMA table_info(orders)")
        cols = [row[1] for row in cur.fetchall()]
        if cols and "customer_email" not in cols:
            cur.execute("ALTER TABLE orders ADD COLUMN customer_email TEXT")
        # 2. Ensure latest brand settings & migrate legacy upi_id -> advance_upi_id (9849052800-2@ybl)
        for k, v in init_db.default_settings().items():
            if k == "advance_upi_id":
                cur.execute("SELECT value FROM settings WHERE key = 'advance_upi_id'")
                existing_upi = cur.fetchone()
                if not existing_upi or not (existing_upi[0] or "").strip() or "anand" in (existing_upi[0] or "").lower():
                    cur.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (k, v))
            else:
                cur.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (k, v))
        cur.execute("DELETE FROM settings WHERE key = 'upi_id'")
        # 3. Migrate legacy owner account to slgecoplates / Slg@13072026 / SLG
        cur.execute("SELECT id, username, full_name FROM users WHERE role = 'owner' ORDER BY id ASC LIMIT 1")
        owner_row = cur.fetchone()
        if owner_row and (owner_row[1] != 'slgecoplates' or owner_row[2] != 'SLG'):
            new_hash = generate_password_hash('Slg@13072026')
            owner_addrs = json.dumps([{
                "id": 1,
                "type": "Factory / Office",
                "name": "SLG",
                "mobile": PRIMARY_PHONE,
                "address": COMPANY_ADDRESS,
                "is_default": True
            }])
            cur.execute(
                "UPDATE users SET username = 'slgecoplates', full_name = 'SLG', mobile = ?, email = ?, password_hash = ?, referral_code = 'SLG-ECO', addresses = ? WHERE id = ?",
                (PRIMARY_PHONE, COMPANY_EMAIL, new_hash, owner_addrs, owner_row[0])
            )
        # 4. Sync 54-item catalog and enforce 50 pcs/pack & zero fixed prices
        cur.execute("SELECT COUNT(*) FROM products")
        prod_count = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM products WHERE category = 'leaf_plates'")
        leaf_count = cur.fetchone()[0]
        if prod_count < 50 or leaf_count < 13:
            cur.execute("DELETE FROM products")
            cur.executemany('''
            INSERT INTO products (name, name_te, category, description, description_te, size, pack_size, price, price_per_piece, in_stock, image_url, badge, rating, reviews_count, is_bestseller)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', init_db.CATALOG_PRODUCTS)
        else:
            cur.execute("UPDATE products SET price = 0.0, price_per_piece = 0.0, pack_size = 50")
        conn.commit()
        conn.close()
    except Exception as e:
        print("Auto init/migrate DB notice:", e)

ensure_db()

# ----------------- GMAIL / HTTPS EMAIL NOTIFICATION SERVICE -----------------
def get_email_provider():
    if os.environ.get("RESEND_API_KEY"):
        return "resend"
    if os.environ.get("BREVO_API_KEY"):
        return "brevo"
    if os.environ.get("SMTP_APP_PASSWORD") or os.environ.get("GMAIL_APP_PASSWORD"):
        return "gmail_smtp"
    return ""

def is_smtp_configured():
    return bool(get_email_provider())

def _send_via_resend(to_email: str, subject: str, html_body: str, text_body: str = "") -> bool:
    api_key = os.environ.get("RESEND_API_KEY", "").strip()
    from_email = os.environ.get("RESEND_FROM_EMAIL", "SLG Eco Plates <onboarding@resend.dev>").strip()
    payload = {
        "from": from_email,
        "to": [to_email],
        "reply_to": COMPANY_EMAIL,
        "subject": subject,
        "html": html_body,
        "text": text_body or subject
    }
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "SLG-Eco-Plates/1.0"
        },
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return 200 <= resp.status < 300

def _send_via_brevo(to_email: str, subject: str, html_body: str, text_body: str = "") -> bool:
    api_key = os.environ.get("BREVO_API_KEY", "").strip()
    sender_email = os.environ.get("BREVO_SENDER_EMAIL") or os.environ.get("SMTP_EMAIL") or COMPANY_EMAIL
    payload = {
        "sender": {"name": COMPANY_SHORT, "email": sender_email},
        "to": [{"email": to_email}],
        "replyTo": {"email": COMPANY_EMAIL, "name": COMPANY_SHORT},
        "subject": subject,
        "htmlContent": html_body,
        "textContent": text_body or subject
    }
    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json"
        },
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return 200 <= resp.status < 300

def _send_email_sync(to_email: str, subject: str, html_body: str, text_body: str = ""):
    to_email = (to_email or "").strip()
    if not to_email or "@" not in to_email:
        return False

    # 1. HTTPS API providers first (works on Render Free tier even if SMTP ports are restricted)
    if os.environ.get("BREVO_API_KEY"):
        try:
            if _send_via_brevo(to_email, subject, html_body, text_body):
                print(f"[EMAIL SENT via Brevo] To: {to_email} | Subject: {subject}")
                return True
        except Exception as e:
            print(f"[BREVO EMAIL ERROR] To: {to_email} | Error: {e}")

    if os.environ.get("RESEND_API_KEY"):
        try:
            if _send_via_resend(to_email, subject, html_body, text_body):
                print(f"[EMAIL SENT via Resend] To: {to_email} | Subject: {subject}")
                return True
        except Exception as e:
            print(f"[RESEND EMAIL ERROR] To: {to_email} | Error: {e}")

    # 2. Gmail SMTP (STARTTLS 587 with automatic SSL 465 fallback)
    smtp_user = os.environ.get("SMTP_EMAIL") or os.environ.get("SMTP_USER") or COMPANY_EMAIL
    smtp_pass = os.environ.get("SMTP_APP_PASSWORD") or os.environ.get("GMAIL_APP_PASSWORD") or ""
    smtp_host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))

    if not smtp_pass:
        print(f"[EMAIL SKIPPED - set SMTP_APP_PASSWORD (or BREVO_API_KEY/RESEND_API_KEY) env var] To: {to_email} | Subject: {subject}")
        return False

    msg = MIMEMultipart("alternative")
    msg["From"] = f"{COMPANY_SHORT} <{smtp_user}>"
    msg["To"] = to_email
    msg["Subject"] = subject
    msg["Reply-To"] = COMPANY_EMAIL
    if text_body:
        msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    raw_msg = msg.as_string()

    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, 465, timeout=15) as server:
                server.login(smtp_user, smtp_pass)
                server.sendmail(smtp_user, [to_email], raw_msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_user, smtp_pass)
                server.sendmail(smtp_user, [to_email], raw_msg)
        print(f"[EMAIL SENT via SMTP:{smtp_port}] To: {to_email} | Subject: {subject}")
        return True
    except Exception as first_err:
        print(f"[EMAIL SMTP:{smtp_port} ERROR] To: {to_email} | Error: {first_err}")
        if smtp_port != 465:
            try:
                with smtplib.SMTP_SSL(smtp_host, 465, timeout=15) as server:
                    server.login(smtp_user, smtp_pass)
                    server.sendmail(smtp_user, [to_email], raw_msg)
                print(f"[EMAIL SENT via SMTP_SSL:465 fallback] To: {to_email} | Subject: {subject}")
                return True
            except Exception as ssl_err:
                print(f"[EMAIL SMTP_SSL:465 ERROR] To: {to_email} | Error: {ssl_err}")
        return False

def send_email_async(to_email: str, subject: str, html_body: str, text_body: str = ""):
    if not to_email or "@" not in str(to_email):
        return
    t = threading.Thread(target=_send_email_sync, args=(to_email, subject, html_body, text_body), daemon=True)
    t.start()

def _build_email_wrapper(title: str, subtitle: str, body_html: str) -> str:
    return f"""
    <!DOCTYPE html>
    <html>
    <body style="margin:0;padding:0;background:#FAF8F2;font-family:'Segoe UI',Arial,sans-serif;color:#1A2E1F;">
      <table width="100%" cellpadding="0" cellspacing="0" style="padding:20px 10px;">
        <tr>
          <td align="center">
            <table width="100%" style="max-width:600px;background:#FFFFFF;border:1px solid #E5DFD3;border-radius:16px;overflow:hidden;">
              <tr>
                <td style="background:#1F6B3A;color:#FFFFFF;padding:22px 24px;text-align:center;">
                  <div style="font-size:20px;font-weight:800;letter-spacing:0.5px;">🌿 SRI LAKSHMI GANAPATHI</div>
                  <div style="font-size:11px;font-weight:700;color:#CFE7B4;letter-spacing:2px;margin-top:3px;">ECO PLATES MANUFACTURERS</div>
                  <div style="font-size:11px;color:#EBF5E9;margin-top:4px;">{COMPANY_TAGLINE} • All-India Delivery</div>
                </td>
              </tr>
              <tr>
                <td style="padding:24px;">
                  <h2 style="margin:0 0 6px;color:#1F6B3A;font-size:19px;">{title}</h2>
                  <p style="margin:0 0 18px;color:#5C6B5E;font-size:13px;">{subtitle}</p>
                  {body_html}
                  <div style="margin-top:24px;padding:14px 16px;background:#EBF5E9;border:1px solid #CFE7B4;border-radius:10px;font-size:12px;color:#1A2E1F;">
                    <div style="font-weight:700;color:#1F6B3A;margin-bottom:6px;">📞 Contact Us (Our Priority Numbers):</div>
                    <div>1st Priority: <b>+91 {PRIMARY_PHONE}</b> (Always Available)</div>
                    <div>2nd Priority: <b>+91 {SECONDARY_PHONE}</b></div>
                    <div>3rd Priority: <b>+91 {THIRD_PHONE}</b></div>
                    <div style="margin-top:6px;">📧 Email: <a href="mailto:{COMPANY_EMAIL}" style="color:#1F6B3A;font-weight:700;">{COMPANY_EMAIL}</a></div>
                  </div>
                </td>
              </tr>
              <tr>
                <td style="background:#F3EFE4;padding:14px 20px;text-align:center;font-size:11px;color:#5C6B5E;">
                  {COMPANY_ADDRESS}<br>
                  <a href="{SITE_URL}" style="color:#1F6B3A;font-weight:700;text-decoration:none;">{SITE_DOMAIN}</a> • Delivering Eco-Friendly Areca & Natural Leaf Plates Across All of India
                </td>
              </tr>
            </table>
          </td>
        </tr>
      </table>
    </body>
    </html>
    """

def _items_html_table(items: list) -> str:
    rows = ""
    for it in items:
        rows += f"""
        <tr>
          <td style="padding:8px 10px;border-bottom:1px solid #EFEAE0;font-size:13px;"><b>{it.get('name','')}</b><br><span style="color:#6B7280;font-size:11px;">{it.get('size','')}</span></td>
          <td style="padding:8px 10px;border-bottom:1px solid #EFEAE0;text-align:center;font-size:13px;font-weight:700;">{it.get('qty',1)} pack(s)</td>
        </tr>
        """
    return f"""
    <table width="100%" cellpadding="0" cellspacing="0" style="border:1px solid #E5DFD3;border-radius:10px;overflow:hidden;margin:14px 0;">
      <tr style="background:#FAF8F2;">
        <th align="left" style="padding:8px 10px;font-size:11px;color:#5C6B5E;text-transform:uppercase;">Item & Size</th>
        <th align="center" style="padding:8px 10px;font-size:11px;color:#5C6B5E;text-transform:uppercase;">Quantity</th>
      </tr>
      {rows}
    </table>
    """

def send_new_order_email_to_company(order_dict: dict):
    order_id = order_dict["id"]
    items = order_dict.get("items", [])
    cust_name = order_dict.get("customer_name", "")
    cust_mobile = order_dict.get("customer_mobile", "")
    cust_email = order_dict.get("customer_email", "") or "Not provided"
    cust_addr = order_dict.get("customer_address", "")
    notes = order_dict.get("delivery_notes", "") or "None"
    pay_mode = order_dict.get("payment_mode", "COD")
    pay_status = order_dict.get("payment_status", "")
    upi_ref_id = (order_dict.get("upi_ref_id") or "").strip()
    advance_upi = order_dict.get("advance_upi_id") or get_setting("advance_upi_id", ADVANCE_UPI_ID)
    is_eluru = pay_mode == "COD"
    pay_note = "Cash on Delivery (Eluru Local Order)" if is_eluru else f"Advance Payment Required — Outside Eluru (UPI: {advance_upi})"

    upi_row = f"<div><b>UPI UTR / Ref ID:</b> <span style='font-family:monospace;color:#1F6B3A;font-weight:700;'>{upi_ref_id}</span> (Please verify receipt)</div>" if upi_ref_id else ""

    body = f"""
    <div style="background:#FAF8F2;border:1px solid #E5DFD3;border-radius:10px;padding:14px;font-size:13px;line-height:1.6;">
      <div><b>Order ID:</b> <span style="color:#1F6B3A;font-family:monospace;font-size:14px;">{order_id}</span></div>
      <div><b>Customer Name:</b> {cust_name}</div>
      <div><b>Customer Mobile:</b> <a href="tel:{cust_mobile}" style="color:#1F6B3A;font-weight:700;">+91 {cust_mobile}</a></div>
      <div><b>Customer Email:</b> {cust_email}</div>
      <div><b>Payment Policy:</b> <span style="color:{'#1F6B3A' if is_eluru else '#B45309'};font-weight:700;">{pay_note}</span></div>
      <div><b>Payment Status:</b> {pay_status}</div>
      {upi_row}
      <div><b>Delivery Address:</b> {cust_addr}</div>
      <div><b>Notes:</b> {notes}</div>
    </div>
    <h3 style="margin:16px 0 4px;font-size:14px;color:#1F6B3A;">Ordered Items ({len(items)} • 50 pcs/pack)</h3>
    {_items_html_table(items)}
    <p style="font-size:12px;color:#5C6B5E;">Please contact the customer to confirm pricing{' and verify advance UPI payment (' + advance_upi + ') prior to dispatch' if not is_eluru else ', packing & Eluru delivery timing'}.</p>
    """
    html = _build_email_wrapper(
        f"🆕 New {'Eluru COD' if is_eluru else 'Outstation (Advance UPI)'} Order: {order_id}",
        f"Placed by {cust_name} (+91 {cust_mobile}) on {order_dict.get('created_at', '')}",
        body
    )
    items_txt = "\n".join([f"- {it.get('name')} ({it.get('size')}) x {it.get('qty')} pack(s) of {it.get('pack', 50)} pcs" for it in items])
    text = (
        f"NEW ORDER RECEIVED ({SITE_DOMAIN}): {order_id}\n"
        f"Customer: {cust_name} (+91 {cust_mobile})\n"
        f"Email: {cust_email}\n"
        f"Address: {cust_addr}\n"
        f"Notes: {notes}\n"
        f"Payment: {pay_note} ({pay_status})\n"
        + (f"UPI UTR / Ref ID: {upi_ref_id}\n" if upi_ref_id else "")
        + f"\nItems:\n{items_txt}\n"
    )
    send_email_async(COMPANY_EMAIL, f"New {'COD' if is_eluru else 'Advance UPI'} Order {order_id} | SLG ({SITE_DOMAIN})", html, text)

def send_advance_upi_submitted_email_to_company(order_dict: dict, upi_ref_id: str):
    order_id = order_dict["id"]
    cust_name = order_dict.get("customer_name", "")
    cust_mobile = order_dict.get("customer_mobile", "")
    advance_upi = get_setting("advance_upi_id", ADVANCE_UPI_ID)
    body = f"""
    <div style="background:#FAF8F2;border:1px solid #E5DFD3;border-radius:10px;padding:14px;font-size:13px;line-height:1.6;">
      <div><b>Order ID:</b> <span style="color:#1F6B3A;font-family:monospace;font-size:14px;">{order_id}</span></div>
      <div><b>Customer:</b> {cust_name} (<a href="tel:{cust_mobile}" style="color:#1F6B3A;font-weight:700;">+91 {cust_mobile}</a>)</div>
      <div><b>Advance UPI ID:</b> <span style="font-family:monospace;font-weight:700;">{advance_upi}</span></div>
      <div><b>Submitted UTR / Ref ID:</b> <span style="font-family:monospace;color:#1F6B3A;font-size:15px;font-weight:800;">{upi_ref_id}</span></div>
      <div><b>Delivery Address:</b> {order_dict.get('customer_address', '')}</div>
    </div>
    <p style="font-size:12px;color:#5C6B5E;margin-top:12px;">Please verify this UTR reference in your PhonePe / YBL account for <b>{advance_upi}</b>, then click <b>Mark Payment Received</b> in your SLG Admin Hub.</p>
    """
    html = _build_email_wrapper(
        f"💳 Advance UPI UTR Submitted: {order_id}",
        f"{cust_name} submitted payment reference {upi_ref_id}",
        body
    )
    text = f"ADVANCE UPI SUBMITTED for {order_id} by {cust_name} (+91 {cust_mobile}). UPI ID: {advance_upi}. UTR/Ref: {upi_ref_id}."
    send_email_async(COMPANY_EMAIL, f"Advance UPI UTR {upi_ref_id} | Order {order_id} | SLG", html, text)

def send_order_placed_email_to_customer(order_dict: dict):
    cust_email = (order_dict.get("customer_email") or "").strip()
    if not cust_email or "@" not in cust_email:
        return
    order_id = order_dict["id"]
    items = order_dict.get("items", [])
    cust_name = order_dict.get("customer_name", "Customer")
    pay_mode = order_dict.get("payment_mode", "COD")
    upi_ref_id = (order_dict.get("upi_ref_id") or "").strip()
    advance_upi = order_dict.get("advance_upi_id") or get_setting("advance_upi_id", ADVANCE_UPI_ID)
    is_eluru = pay_mode == "COD"
    pay_summary = (
        "Cash on Delivery (COD) — Available for Eluru"
        if is_eluru
        else f"Advance Payment Required (Outside Eluru) — Official SLG UPI: {advance_upi}"
    )
    extra_upi = ""
    if not is_eluru:
        extra_upi = f"""
        <div style="background:#FFFBEB;border:1px solid #FCD34D;border-radius:10px;padding:12px;font-size:12px;color:#78350F;margin:12px 0;">
          <b>💳 Advance Payment UPI (Outside Eluru Orders):</b><br>
          UPI ID: <span style="font-family:monospace;font-size:13px;font-weight:800;color:#1F6B3A;">{advance_upi}</span><br>
          {f"Submitted UTR / Ref ID: <b>{upi_ref_id}</b> (Verification Pending)" if upi_ref_id else "Please contact our SLG team to confirm the final price first, then pay the advance to the UPI ID above."}
        </div>
        """
    body = f"""
    <p style="font-size:13px;line-height:1.6;">Namaste <b>{cust_name}</b>,</p>
    <p style="font-size:13px;line-height:1.6;">
      Thank you for placing your order with <b>SLG — Sri Lakshmi Ganapathi Eco Plates Manufacturers</b> (<a href="{SITE_URL}" style="color:#1F6B3A;font-weight:700;">{SITE_DOMAIN}</a>)!
      {'Our team will contact you shortly with the best pricing and arrange Eluru doorstep delivery.' if is_eluru else 'Since your delivery address is outside Eluru, Cash on Delivery is not available. Please contact our SLG team on the numbers below to confirm pricing and complete advance payment via UPI so we can dispatch your order promptly.'}
    </p>
    <div style="background:#FAF8F2;border:1px solid #E5DFD3;border-radius:10px;padding:14px;font-size:13px;line-height:1.6;margin:12px 0;">
      <div><b>Order ID:</b> <span style="color:#1F6B3A;font-family:monospace;">{order_id}</span></div>
      <div><b>Status:</b> {'Placed' if is_eluru else 'Order Request Placed (' + ('UTR Verification Pending' if upi_ref_id else 'Awaiting Payment Confirmation') + ')'}</div>
      <div><b>Payment Mode:</b> {pay_summary}</div>
      <div><b>Delivery Address:</b> {order_dict.get('customer_address','')}</div>
    </div>
    {extra_upi}
    {_items_html_table(items)}
    <p style="font-size:12px;color:#5C6B5E;">You will receive email updates when your order is <b>Out for Delivery</b> and when it is <b>Delivered</b>.</p>
    """
    html = _build_email_wrapper(
        f"✅ Order {'Confirmed' if is_eluru else 'Request Received'}: {order_id}",
        "Thank you for choosing 100% natural areca & leaf eco dinnerware!",
        body
    )
    text = f"Namaste {cust_name}, your order {order_id} with SLG ({SITE_DOMAIN}) has been received. Payment: {pay_summary}." + (f" UTR: {upi_ref_id}." if upi_ref_id else "") + f" Contact SLG: {COMPANY_PHONES_STR}."
    send_email_async(cust_email, f"Order {'Received' if is_eluru else 'Request (Advance UPI)'}: {order_id} | SLG Eco Plates", html, text)

def send_status_email_to_customer(order_dict: dict, new_status: str):
    cust_email = (order_dict.get("customer_email") or "").strip()
    if not cust_email or "@" not in cust_email:
        return
    if new_status not in ("Out for Delivery", "Delivered"):
        return
    order_id = order_dict["id"]
    cust_name = order_dict.get("customer_name", "Customer")
    items = order_dict.get("items", [])

    if new_status == "Out for Delivery":
        title = f"🚚 Order {order_id} is Out for Delivery!"
        subtitle = "Your eco-friendly plates are on the way to your doorstep."
        msg = "Exciting news! Your order has been dispatched and is now <b>Out for Delivery</b>. Please keep your phone reachable for a smooth delivery."
        subject = f"Out for Delivery: Order {order_id} | Sri Lakshmi Ganapathi Eco Plates"
    else:
        title = f"🎉 Order {order_id} Delivered Successfully!"
        subtitle = "Thank you for dining sustainably with us!"
        msg = "Your order has been <b>Delivered</b>! Thank you for choosing 100% natural, biodegradable plates from Sri Lakshmi Ganapathi - Eco Plates Manufacturers. We look forward to serving you again!"
        subject = f"Delivered: Order {order_id} | Sri Lakshmi Ganapathi Eco Plates"

    body = f"""
    <p style="font-size:13px;line-height:1.6;">Namaste <b>{cust_name}</b>,</p>
    <p style="font-size:13px;line-height:1.6;">{msg}</p>
    <div style="background:#FAF8F2;border:1px solid #E5DFD3;border-radius:10px;padding:14px;font-size:13px;line-height:1.6;margin:12px 0;">
      <div><b>Order ID:</b> <span style="color:#1F6B3A;font-family:monospace;">{order_id}</span></div>
      <div><b>Current Status:</b> <span style="color:#1F6B3A;font-weight:700;">{new_status}</span></div>
      <div><b>Delivery Address:</b> {order_dict.get('customer_address','')}</div>
    </div>
    {_items_html_table(items)}
    """
    html = _build_email_wrapper(title, subtitle, body)
    text = f"Namaste {cust_name}, your Sri Lakshmi Ganapathi Eco Plates order {order_id} status is now: {new_status}. Delivery Address: {order_dict.get('customer_address','')}. Contact us: {COMPANY_PHONES_STR}."
    send_email_async(cust_email, subject, html, text)

JWT_SECRET = os.environ.get("JWT_SECRET", "slg_eco_eluru_super_secret_jwt_key_2026")
JWT_ALGORITHM = "HS256"

app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static")

# Helper DB connection
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# Helper for settings
def get_setting(key: str, default: str = "") -> str:
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = cur.fetchone()
        return row["value"] if row else default

def get_all_settings():
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT key, value FROM settings")
        rows = cur.fetchall()
        return {r["key"]: r["value"] for r in rows}

# Authentication Helpers
def create_token(user_id: int, username: str, role: str) -> str:
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "exp": datetime.utcnow() + timedelta(days=30)
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

def decode_token(token: str):
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except Exception:
        return None

def get_current_user():
    auth_header = request.headers.get("Authorization", "")
    if not auth_header:
        return None
    parts = auth_header.split(" ")
    if len(parts) == 2 and parts[0].lower() == "bearer":
        token = parts[1]
    else:
        token = auth_header
    payload = decode_token(token)
    if not payload:
        return None
    user_id = int(payload["sub"])
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, username, full_name, mobile, email, role, referral_code, wallet_balance, addresses FROM users WHERE id = ?", (user_id,))
        row = cur.fetchone()
        if row:
            u = dict(row)
            try:
                u["addresses"] = json.loads(u["addresses"])
            except Exception:
                u["addresses"] = []
            return u
    return None

# ----------------- AUTH ENDPOINTS -----------------

@app.route("/api/auth/register", methods=["POST"])
def register():
    data = request.get_json(force=True) or {}
    full_name = data.get("full_name", "").strip()
    username = data.get("username", "").strip()
    password = data.get("password", "")
    mobile = data.get("mobile", "").strip().replace(" ", "").replace("-", "")
    email = data.get("email", "").strip()
    address = data.get("address", "").strip()
    ref_code = data.get("referral_code", "").strip()

    if len(password) < 8:
        return jsonify({"detail": "Password must be at least 8 characters long"}), 400
    if len(mobile) < 10:
        return jsonify({"detail": "Please enter a valid 10-digit mobile number"}), 400

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM users WHERE LOWER(username) = LOWER(?)", (username,))
        if cur.fetchone():
            return jsonify({"detail": "Username is already taken. Please choose another."}), 400

        cur.execute("SELECT id FROM users WHERE mobile = ?", (mobile,))
        if cur.fetchone():
            return jsonify({"detail": "An account already exists with this mobile number. Please login."}), 400

        base_ref = "SLG" + full_name[:3].upper().replace(" ", "A")
        cur.execute("SELECT COUNT(*) as cnt FROM users")
        cnt = cur.fetchone()["cnt"] + 101
        user_ref_code = f"{base_ref}{cnt}"

        referred_by_user = None
        friend_reward_amt = float(get_setting("friend_reward_amt", "50"))
        wallet_bal = 0.0

        if ref_code:
            cur.execute("SELECT id, username FROM users WHERE referral_code = ?", (ref_code.upper(),))
            ref_row = cur.fetchone()
            if ref_row:
                referred_by_user = ref_row["username"]
                wallet_bal = friend_reward_amt

        initial_addresses = []
        if address:
            initial_addresses.append({
                "id": 1,
                "type": "Home",
                "name": full_name,
                "mobile": mobile,
                "address": address,
                "is_default": False
            })

        pw_hash = generate_password_hash(password)
        now_str = datetime.now().isoformat()

        cur.execute('''
        INSERT INTO users (username, full_name, mobile, email, password_hash, role, referral_code, referred_by, wallet_balance, addresses, created_at)
        VALUES (?, ?, ?, ?, ?, 'customer', ?, ?, ?, ?, ?)
        ''', (
            username, full_name, mobile, email, pw_hash, user_ref_code,
            referred_by_user, wallet_bal, json.dumps(initial_addresses), now_str
        ))
        user_id = cur.lastrowid

        if referred_by_user:
            cur.execute("SELECT id FROM users WHERE username = ?", (referred_by_user,))
            ref_id_row = cur.fetchone()
            if ref_id_row:
                referrer_reward = float(get_setting("referrer_reward_amt", "100"))
                cur.execute('''
                INSERT INTO referrals (referrer_user_id, referred_user_id, referrer_reward, friend_reward, status, created_at)
                VALUES (?, ?, ?, ?, 'pending', ?)
                ''', (ref_id_row["id"], user_id, referrer_reward, friend_reward_amt, now_str))

        conn.commit()

        token = create_token(user_id, username, "customer")
        return jsonify({
            "success": True,
            "token": token,
            "user": {
                "id": user_id,
                "username": username,
                "full_name": full_name,
                "mobile": mobile,
                "email": email,
                "role": "customer",
                "referral_code": user_ref_code,
                "wallet_balance": wallet_bal,
                "addresses": initial_addresses
            }
        })

@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json(force=True) or {}
    clean_user = data.get("username", "").strip()
    password = data.get("password", "")

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute('''
        SELECT id, username, full_name, mobile, email, password_hash, role, referral_code, wallet_balance, addresses
        FROM users
        WHERE LOWER(username) = LOWER(?) OR mobile = ?
        ''', (clean_user, clean_user))
        user_row = cur.fetchone()

        if not user_row:
            return jsonify({"detail": "Account not found. Please register to login."}), 404

        if not check_password_hash(user_row["password_hash"], password):
            return jsonify({"detail": "Incorrect password. Please try again."}), 401

        user_dict = dict(user_row)
        user_id = user_dict["id"]
        role = user_dict["role"]

        try:
            addresses = json.loads(user_dict["addresses"])
        except Exception:
            addresses = []

        token = create_token(user_id, user_dict["username"], role)

        return jsonify({
            "success": True,
            "token": token,
            "user": {
                "id": user_id,
                "username": user_dict["username"],
                "full_name": user_dict["full_name"],
                "mobile": user_dict["mobile"],
                "email": user_dict["email"],
                "role": role,
                "referral_code": user_dict["referral_code"],
                "wallet_balance": user_dict["wallet_balance"],
                "addresses": addresses
            }
        })

@app.route("/api/auth/send-otp", methods=["POST"])
def send_otp():
    data = request.get_json(force=True) or {}
    mobile = data.get("mobile", "").strip().replace(" ", "").replace("-", "")
    if len(mobile) < 10:
        return jsonify({"detail": "Invalid mobile number"}), 400
    return jsonify({
        "success": True,
        "message": f"6-digit OTP sent to {mobile} via SMS",
        "mock_otp": "123456"
    })

@app.route("/api/auth/verify-otp", methods=["POST"])
def verify_otp():
    data = request.get_json(force=True) or {}
    otp = data.get("otp", "").strip()
    if otp == "123456" or len(otp) == 6:
        return jsonify({"success": True, "message": "OTP verified successfully"})
    return jsonify({"detail": "Invalid OTP code. Please enter 123456."}), 400

@app.route("/api/auth/reset-password", methods=["POST"])
def reset_password():
    data = request.get_json(force=True) or {}
    mobile = data.get("mobile", "").strip().replace(" ", "").replace("-", "")
    new_pw = data.get("new_password", "")
    if len(new_pw) < 8:
        return jsonify({"detail": "Password must be at least 8 characters"}), 400

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM users WHERE mobile = ?", (mobile,))
        user = cur.fetchone()
        if not user:
            return jsonify({"detail": "No account found with this mobile number"}), 404

        new_hash = generate_password_hash(new_pw)
        cur.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user["id"]))
        conn.commit()

    return jsonify({"success": True, "message": "Password reset successfully. You can now login."})

@app.route("/api/auth/me", methods=["GET"])
def get_me():
    user = get_current_user()
    if not user:
        return jsonify({"detail": "Authentication required"}), 401
    return jsonify({"success": True, "user": user})

@app.route("/api/auth/profile", methods=["PUT"])
def update_profile():
    user = get_current_user()
    if not user:
        return jsonify({"detail": "Authentication required"}), 401
    data = request.get_json(force=True) or {}
    user_id = user["id"]
    with get_db() as conn:
        cur = conn.cursor()
        full_name = data.get("full_name", user["full_name"]).strip()
        email = data.get("email", user.get("email", "")).strip()
        mobile = data.get("mobile", user.get("mobile", "")).strip().replace(" ", "").replace("-", "")
        if mobile and mobile != user["mobile"]:
            cur.execute("SELECT id FROM users WHERE mobile = ? AND id != ?", (mobile, user_id))
            if cur.fetchone():
                return jsonify({"detail": "Mobile number already in use by another account"}), 400
        else:
            mobile = user["mobile"]

        addresses = data.get("addresses", user.get("addresses", []))
        cur.execute('''
        UPDATE users SET full_name = ?, email = ?, mobile = ?, addresses = ? WHERE id = ?
        ''', (full_name, email, mobile, json.dumps(addresses), user_id))
        conn.commit()

        cur.execute("SELECT id, username, full_name, mobile, email, role, referral_code, wallet_balance, addresses FROM users WHERE id = ?", (user_id,))
        updated_row = cur.fetchone()
        u = dict(updated_row)
        try:
            u["addresses"] = json.loads(u["addresses"])
        except Exception:
            u["addresses"] = []
    return jsonify({"success": True, "message": "Profile updated successfully", "user": u})

# ----------------- PRODUCTS ENDPOINTS -----------------

@app.route("/api/products", methods=["GET"])
def get_products():
    category = request.args.get("category")
    search = request.args.get("search")
    sort = request.args.get("sort")
    bestseller_only = request.args.get("bestseller_only") == "true"

    with get_db() as conn:
        cur = conn.cursor()
        query = "SELECT * FROM products WHERE 1=1"
        params = []

        if category and category != "all":
            query += " AND category = ?"
            params.append(category)

        if bestseller_only:
            query += " AND is_bestseller = 1"

        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            query += " AND (LOWER(name) LIKE ? OR LOWER(name_te) LIKE ? OR LOWER(description) LIKE ? OR LOWER(size) LIKE ?)"
            params.extend([term, term, term, term])

        if sort == "price_asc":
            query += " ORDER BY price ASC"
        elif sort == "price_desc":
            query += " ORDER BY price DESC"
        elif sort == "rating":
            query += " ORDER BY rating DESC"
        else:
            query += " ORDER BY is_bestseller DESC, id ASC"

        cur.execute(query, params)
        rows = cur.fetchall()
        products = [dict(r) for r in rows]
        return jsonify({"success": True, "count": len(products), "products": products})

@app.route("/api/products/<int:product_id>", methods=["GET"])
def get_product(product_id):
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM products WHERE id = ?", (product_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"detail": "Product not found"}), 404
        product = dict(row)

        cur.execute("SELECT * FROM products WHERE category = ? AND id != ? LIMIT 4", (product["category"], product_id))
        related = [dict(r) for r in cur.fetchall()]
        product["related_products"] = related

        return jsonify({"success": True, "product": product})

@app.route("/api/products", methods=["POST"])
def create_product():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    data = request.get_json(force=True) or {}
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute('''
        INSERT INTO products (name, name_te, category, description, description_te, size, pack_size, price, price_per_piece, in_stock, image_url, badge, is_bestseller)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            data.get("name"), data.get("name_te"), data.get("category"), data.get("description", ""), data.get("description_te", ""),
            data.get("size"), int(data.get("pack_size", 25)), float(data.get("price")), float(data.get("price_per_piece")), int(data.get("in_stock", 1)),
            data.get("image_url", "/static/assets/images/round_plate_set.jpg"), data.get("badge", ""), int(data.get("is_bestseller", 0))
        ))
        conn.commit()
        return jsonify({"success": True, "id": cur.lastrowid, "message": "Product created successfully"})

@app.route("/api/products/<int:product_id>", methods=["PUT"])
def update_product(product_id):
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    data = request.get_json(force=True) or {}
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute('''
        UPDATE products
        SET name = ?, name_te = ?, category = ?, description = ?, description_te = ?, size = ?,
            pack_size = ?, price = ?, price_per_piece = ?, in_stock = ?, image_url = ?, badge = ?, is_bestseller = ?
        WHERE id = ?
        ''', (
            data.get("name"), data.get("name_te"), data.get("category"), data.get("description", ""), data.get("description_te", ""),
            data.get("size"), int(data.get("pack_size", 25)), float(data.get("price")), float(data.get("price_per_piece")), int(data.get("in_stock", 1)),
            data.get("image_url"), data.get("badge", ""), int(data.get("is_bestseller", 0)), product_id
        ))
        conn.commit()
        return jsonify({"success": True, "message": "Product updated successfully"})

@app.route("/api/products/<int:product_id>", methods=["DELETE"])
def delete_product(product_id):
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM products WHERE id = ?", (product_id,))
        conn.commit()
        return jsonify({"success": True, "message": "Product deleted successfully"})

# ----------------- COUPONS ENDPOINTS -----------------

@app.route("/api/coupons/active", methods=["GET"])
def get_active_coupons():
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM coupons WHERE is_active = 1 ORDER BY discount_value DESC")
        rows = cur.fetchall()
        return jsonify({"success": True, "coupons": [dict(r) for r in rows]})

@app.route("/api/coupons/validate", methods=["POST"])
def validate_coupon():
    data = request.get_json(force=True) or {}
    code = data.get("code", "").strip().upper()
    subtotal = float(data.get("subtotal", 0.0))
    user = get_current_user()

    if not code:
        return jsonify({"detail": "Coupon code is required"}), 400

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM coupons WHERE code = ? AND is_active = 1", (code,))
        coupon = cur.fetchone()
        if not coupon:
            return jsonify({"detail": "Invalid coupon code. Please check and try again."}), 400

        c = dict(coupon)
        if subtotal < c["min_order"]:
            return jsonify({"detail": f"Coupon requires a minimum order of ₹{int(c['min_order'])}. Add items worth ₹{int(c['min_order'] - subtotal)} more to qualify."}), 400

        if c["times_used"] >= c["usage_limit"]:
            return jsonify({"detail": "Coupon usage limit has been reached."}), 400

        if c["first_order_only"] and user:
            cur.execute("SELECT COUNT(*) as cnt FROM orders WHERE user_id = ?", (user["id"],))
            cnt = cur.fetchone()["cnt"]
            if cnt > 0:
                return jsonify({"detail": "This coupon is valid only for first-time customers."}), 400

        if c["discount_type"] == "percent":
            discount = round((subtotal * c["discount_value"]) / 100.0, 2)
        else:
            discount = round(c["discount_value"], 2)

        if discount > subtotal:
            discount = subtotal

        return jsonify({
            "success": True,
            "code": c["code"],
            "discount": discount,
            "discount_type": c["discount_type"],
            "discount_value": c["discount_value"],
            "message": f"Coupon applied! You saved ₹{discount}"
        })

@app.route("/api/coupons", methods=["GET"])
def get_all_coupons():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM coupons ORDER BY id DESC")
        return jsonify({"success": True, "coupons": [dict(r) for r in cur.fetchall()]})

@app.route("/api/coupons", methods=["POST"])
def create_coupon():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    data = request.get_json(force=True) or {}
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute('''
        INSERT INTO coupons (code, description, discount_type, discount_value, min_order, start_date, end_date, usage_limit, first_order_only, category_limit, is_active, show_banner, banner_text)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            data.get("code", "").strip().upper(), data.get("description", ""), data.get("discount_type", "percent"), float(data.get("discount_value", 10)),
            float(data.get("min_order", 0)), data.get("start_date", "2026-01-01"), data.get("end_date", "2026-12-31"), int(data.get("usage_limit", 1000)),
            int(data.get("first_order_only", 0)), data.get("category_limit", "all"), int(data.get("is_active", 1)), int(data.get("show_banner", 1)), data.get("banner_text", "")
        ))
        conn.commit()
        return jsonify({"success": True, "message": "Coupon created successfully"})

@app.route("/api/coupons/<int:coupon_id>", methods=["PUT"])
def update_coupon(coupon_id):
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    data = request.get_json(force=True) or {}
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute('''
        UPDATE coupons
        SET code = ?, description = ?, discount_type = ?, discount_value = ?, min_order = ?,
            start_date = ?, end_date = ?, usage_limit = ?, first_order_only = ?, category_limit = ?,
            is_active = ?, show_banner = ?, banner_text = ?
        WHERE id = ?
        ''', (
            data.get("code", "").strip().upper(), data.get("description", ""), data.get("discount_type", "percent"), float(data.get("discount_value", 10)),
            float(data.get("min_order", 0)), data.get("start_date", "2026-01-01"), data.get("end_date", "2026-12-31"), int(data.get("usage_limit", 1000)),
            int(data.get("first_order_only", 0)), data.get("category_limit", "all"), int(data.get("is_active", 1)), int(data.get("show_banner", 1)), data.get("banner_text", ""),
            coupon_id
        ))
        conn.commit()
        return jsonify({"success": True, "message": "Coupon updated successfully"})

@app.route("/api/coupons/<int:coupon_id>", methods=["DELETE"])
def delete_coupon(coupon_id):
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM coupons WHERE id = ?", (coupon_id,))
        conn.commit()
        return jsonify({"success": True, "message": "Coupon deleted successfully"})

# ----------------- ORDERS ENDPOINTS -----------------

def generate_order_id(conn):
    now = datetime.now()
    prefix = f"SLG-{now.strftime('%y%m')}-"
    cur = conn.cursor()
    cur.execute("SELECT id FROM orders WHERE id LIKE ? ORDER BY id DESC LIMIT 1", (f"{prefix}%",))
    row = cur.fetchone()
    if row:
        last_id = row["id"]
        try:
            num = int(last_id.split("-")[-1]) + 1
        except Exception:
            num = 1
    else:
        num = 1
    return f"{prefix}{num:04d}"

@app.route("/api/orders", methods=["POST"])
def place_order():
    data = request.get_json(force=True) or {}
    items = data.get("items", [])
    if not items:
        return jsonify({"detail": "Cart is empty"}), 400

    user = get_current_user()
    cust_name = (data.get("customer_name") or "").strip()
    cust_mobile = (data.get("customer_mobile") or "").strip()
    cust_email = (data.get("customer_email") or (user.get("email") if user else "") or "").strip()
    cust_address = (data.get("customer_address") or "").strip()
    delivery_notes = (data.get("delivery_notes") or "").strip()

    if not cust_name or not cust_mobile:
        return jsonify({"detail": "Please provide recipient name and mobile number"}), 400
    if not cust_address:
        return jsonify({"detail": "Please provide your full delivery address"}), 400

    with get_db() as conn:
        cur = conn.cursor()
        order_id = generate_order_id(conn)

        order_items_data = []
        for it in items:
            cur.execute("SELECT id, name, size, pack_size, in_stock FROM products WHERE id = ?", (it.get("id"),))
            p = cur.fetchone()
            if not p:
                return jsonify({"detail": f"Product {it.get('name')} not found"}), 400
            qty = max(1, int(it.get("qty", 1)))
            order_items_data.append({
                "id": p["id"],
                "name": p["name"],
                "size": p["size"],
                "pack": p["pack_size"],
                "price": 0.0,
                "qty": qty,
                "total": 0.0
            })

        # Enforce COD ONLY for Eluru; all other cities/areas/states require advance payment via SLG UPI
        delivery_city = (data.get("delivery_city") or "").strip()
        delivery_pincode = (data.get("delivery_pincode") or "").strip()
        is_eluru = is_eluru_location(delivery_city, delivery_pincode, cust_address)
        advance_upi = get_setting("advance_upi_id", ADVANCE_UPI_ID) or ADVANCE_UPI_ID
        raw_utr = (data.get("upi_ref_id") or "").strip()
        upi_ref_id = None

        if is_eluru:
            payment_mode = "COD"
            payment_status = "Cash on Delivery (Eluru)"
        else:
            payment_mode = "Advance Payment"
            if raw_utr:
                if len(raw_utr) < 8:
                    return jsonify({"detail": "Please enter a valid UPI Transaction / UTR Reference ID (at least 8 characters), or leave blank to pay after contacting SLG."}), 400
                upi_ref_id = raw_utr
                payment_status = "Advance Paid - UTR Verification Pending"
            else:
                payment_status = "Payment Pending - Contact SLG"

        order_status = "Placed"
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        user_id = user["id"] if user else None

        cur.execute('''
        INSERT INTO orders (
            id, user_id, customer_name, customer_mobile, customer_email, customer_address, delivery_notes,
            items_json, subtotal, bulk_discount, coupon_code, coupon_discount,
            referral_credit_used, delivery_fee, gst_amount, total_amount, payment_mode,
            payment_status, upi_ref_id, order_status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, NULL, 0, 0, 0, 0, 0, ?, ?, ?, ?, ?, ?)
        ''', (
            order_id, user_id, cust_name, cust_mobile, cust_email,
            cust_address, delivery_notes, json.dumps(order_items_data),
            payment_mode, payment_status, upi_ref_id, order_status, now_str, now_str
        ))

        items_summary_lines = [f"• {it['name']} ({it['size']}) × {it['qty']} pack(s) of {it['pack']} pcs" for it in order_items_data]
        items_text = "\n".join(items_summary_lines)

        pay_label = (
            "Cash on Delivery (Eluru)"
            if is_eluru
            else f"Advance Payment Required (Outside Eluru • UPI: {advance_upi})" + (f" | UTR: {upi_ref_id}" if upi_ref_id else "")
        )
        notification_title = f"New {'COD' if is_eluru else 'Outstation'} Order: {order_id}"
        notification_msg = (
            f"🌿 NEW ORDER RECEIVED (SLG - {SITE_DOMAIN})!\n"
            f"Order ID: {order_id}\n"
            f"Customer: {cust_name} ({cust_mobile})\n"
            f"Email: {cust_email or 'Not provided'}\n"
            f"Delivery Address: {cust_address}\n"
            f"Notes: {delivery_notes or 'None'}\n"
            f"\nItems (50 pcs/pack):\n{items_text}\n\n"
            f"Pricing: Price on Request (Contact customer directly)\n"
            f"Payment: {pay_label}\n"
            f"Status: Placed"
        )

        cur.execute('''
        INSERT INTO notifications (type, title, message, target, target_id, data_json, created_at)
        VALUES ('order_placed', ?, ?, 'owner', '1', ?, ?)
        ''', (
            notification_title,
            notification_msg,
            json.dumps({"order_id": order_id, "mobile": cust_mobile, "email": cust_email, "is_eluru": is_eluru, "upi_ref_id": upi_ref_id}),
            now_str
        ))

        conn.commit()

        # Send Gmail notifications in background (Company inbox + Customer confirmation)
        order_dict = {
            "id": order_id,
            "customer_name": cust_name,
            "customer_mobile": cust_mobile,
            "customer_email": cust_email,
            "customer_address": cust_address,
            "delivery_notes": delivery_notes,
            "items": order_items_data,
            "payment_mode": payment_mode,
            "payment_status": payment_status,
            "upi_ref_id": upi_ref_id,
            "advance_upi_id": advance_upi,
            "created_at": now_str
        }
        send_new_order_email_to_company(order_dict)
        send_order_placed_email_to_customer(order_dict)

        encoded_msg = urllib.parse.quote(notification_msg)
        primary_wa_link = f"https://api.whatsapp.com/send?phone=91{PRIMARY_PHONE}&text={encoded_msg}"
        cust_wa_msg = (
            f"Thank you for ordering with SLG ({SITE_DOMAIN})! Your Eluru order {order_id} has been placed (Cash on Delivery). Our team will contact you shortly for best price confirmation."
            if is_eluru
            else f"Thank you for submitting order request {order_id} with SLG ({SITE_DOMAIN})! Since delivery is outside Eluru, please contact our SLG team ({COMPANY_PHONES_STR}) for price & advance payment via UPI {advance_upi}."
        )
        cust_wa_link = f"https://api.whatsapp.com/send?phone=91{cust_mobile}&text={urllib.parse.quote(cust_wa_msg)}"

        return jsonify({
            "success": True,
            "order_id": order_id,
            "total_amount": 0,
            "is_eluru": is_eluru,
            "payment_mode": payment_mode,
            "payment_status": payment_status,
            "upi_ref_id": upi_ref_id,
            "advance_upi_id": advance_upi,
            "order_status": order_status,
            "customer_email": cust_email,
            "owner_whatsapp_url": primary_wa_link,
            "customer_whatsapp_url": cust_wa_link,
            "message": (
                "Eluru order placed (Cash on Delivery)! SLG team will contact you shortly for price details."
                if is_eluru
                else (
                    f"Order request placed with UTR {upi_ref_id}! SLG team will verify payment on {advance_upi} & dispatch."
                    if upi_ref_id
                    else f"Order request received! Outside Eluru orders require advance payment via UPI {advance_upi} after confirming price with SLG."
                )
            )
        })

@app.route("/api/orders/my-orders", methods=["GET"])
def get_my_orders():
    user = get_current_user()
    if not user:
        return jsonify({"detail": "Authentication required"}), 401
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM orders WHERE user_id = ? OR customer_mobile = ? ORDER BY created_at DESC", (user["id"], user["mobile"]))
        rows = cur.fetchall()
        orders = []
        for r in rows:
            o = dict(r)
            try:
                o["items"] = json.loads(o["items_json"])
            except Exception:
                o["items"] = []
            orders.append(o)
        return jsonify({"success": True, "orders": orders})

@app.route("/api/orders/<order_id>", methods=["GET"])
def get_order_by_id(order_id):
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"detail": "Order not found"}), 404
        order = dict(row)
        try:
            order["items"] = json.loads(order["items_json"])
        except Exception:
            order["items"] = []
        return jsonify({"success": True, "order": order})

@app.route("/api/orders/<order_id>/cancel", methods=["POST"])
def cancel_order(order_id):
    user = get_current_user()
    if not user:
        return jsonify({"detail": "Authentication required"}), 401
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"detail": "Order not found"}), 404
        order = dict(row)
        if order["order_status"] != "Placed":
            return jsonify({"detail": f"Cannot cancel order once it is {order['order_status']}"}), 400

        cur.execute("UPDATE orders SET order_status = 'Cancelled', updated_at = ? WHERE id = ?", (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), order_id))
        if order.get("referral_credit_used", 0) > 0 and order.get("user_id"):
            cur.execute("UPDATE users SET wallet_balance = wallet_balance + ? WHERE id = ?", (order["referral_credit_used"], order["user_id"]))
        conn.commit()
        return jsonify({"success": True, "message": "Order cancelled successfully"})

@app.route("/api/orders/<order_id>/submit-upi", methods=["POST"])
def submit_upi_reference(order_id):
    data = request.get_json(force=True) or {}
    upi_ref_id = (data.get("upi_ref_id") or "").strip()
    if len(upi_ref_id) < 8:
        return jsonify({"detail": "Please enter a valid UPI Transaction / UTR Reference ID (at least 8 characters)."}), 400

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"detail": "Order not found"}), 404
        order = dict(row)
        if order.get("payment_mode") == "COD":
            return jsonify({"detail": "Eluru orders are Cash on Delivery (COD) only. No advance UPI payment is required."}), 400

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        new_payment_status = "Advance Paid - UTR Verification Pending"
        cur.execute(
            "UPDATE orders SET upi_ref_id = ?, payment_status = ?, updated_at = ? WHERE id = ?",
            (upi_ref_id, new_payment_status, now_str, order_id)
        )
        advance_upi = get_setting("advance_upi_id", ADVANCE_UPI_ID) or ADVANCE_UPI_ID
        cur.execute('''
        INSERT INTO notifications (type, title, message, target, target_id, data_json, created_at)
        VALUES ('upi_submitted', ?, ?, 'owner', '1', ?, ?)
        ''', (
            f"Advance UPI UTR: {order_id}",
            f"Customer {order.get('customer_name')} ({order.get('customer_mobile')}) submitted UTR '{upi_ref_id}' for outside-Eluru order {order_id} (UPI: {advance_upi}). Please verify and mark payment received.",
            json.dumps({"order_id": order_id, "upi_ref_id": upi_ref_id, "advance_upi_id": advance_upi}),
            now_str
        ))
        conn.commit()

        send_advance_upi_submitted_email_to_company(order, upi_ref_id)

        return jsonify({
            "success": True,
            "order_id": order_id,
            "upi_ref_id": upi_ref_id,
            "payment_status": new_payment_status,
            "advance_upi_id": advance_upi,
            "message": f"UTR {upi_ref_id} submitted! Our SLG team has been notified to verify payment on {advance_upi}."
        })

@app.route("/api/upi/qr", methods=["GET"])
def generate_upi_qr():
    advance_upi = get_setting("advance_upi_id", ADVANCE_UPI_ID) or ADVANCE_UPI_ID
    order_id = (request.args.get("order_id") or "SLG-ADVANCE").strip()
    amount_raw = (request.args.get("amount") or "").strip()
    params = {
        "pa": advance_upi,
        "pn": "SLG Eco Plates",
        "cu": "INR",
        "tn": f"SLG Order {order_id}"
    }
    try:
        amt = float(amount_raw) if amount_raw else 0
        if amt > 0:
            params["am"] = f"{amt:.2f}"
    except ValueError:
        pass
    upi_uri = "upi://pay?" + urllib.parse.urlencode(params)
    qr = qrcode.QRCode(version=1, box_size=8, border=2)
    qr.add_data(upi_uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1F6B3A", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return send_file(buf, mimetype="image/png", download_name=f"slg-upi-{order_id}.png")

# ----------------- OWNER DASHBOARD API -----------------

@app.route("/api/owner/overview", methods=["GET"])
def get_owner_overview():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403

    with get_db() as conn:
        cur = conn.cursor()
        today_str = datetime.now().strftime("%Y-%m-%d")

        cur.execute("SELECT COUNT(*) as count, COALESCE(SUM(total_amount), 0) as total FROM orders WHERE created_at LIKE ? AND order_status != 'Cancelled'", (f"{today_str}%",))
        today_row = cur.fetchone()
        today_count = today_row["count"]
        today_revenue = round(today_row["total"], 2)

        cur.execute("SELECT COUNT(*) as count FROM orders WHERE order_status IN ('Placed', 'Confirmed', 'Packed', 'Out for Delivery')")
        to_be_delivered = cur.fetchone()["count"]

        cur.execute("SELECT COUNT(*) as count FROM orders WHERE order_status = 'Delivered' AND updated_at LIKE ?", (f"{today_str}%",))
        delivered_today = cur.fetchone()["count"]

        month_str = datetime.now().strftime("%Y-%m")
        cur.execute("SELECT COALESCE(SUM(total_amount), 0) as total FROM orders WHERE created_at LIKE ? AND order_status = 'Delivered'", (f"{month_str}%",))
        this_month_earnings = round(cur.fetchone()["total"], 2)

        cur.execute("SELECT COALESCE(SUM(total_amount), 0) as total FROM orders WHERE order_status = 'Delivered'")
        lifetime_earnings = round(cur.fetchone()["total"], 2)

        cur.execute("SELECT COALESCE(SUM(total_amount), 0) as total FROM orders WHERE payment_mode = 'COD' AND order_status IN ('Placed', 'Confirmed', 'Packed', 'Out for Delivery')")
        cod_to_collect = round(cur.fetchone()["total"], 2)

        cur.execute("SELECT COUNT(*) as count FROM orders WHERE payment_mode != 'COD' AND payment_status = 'Advance Paid - UTR Verification Pending'")
        upi_pending_count = cur.fetchone()["count"]

        cur.execute("SELECT COUNT(*) as count FROM notifications WHERE target = 'owner' AND is_read = 0")
        unread_notifications = cur.fetchone()["count"]

        return jsonify({
            "success": True,
            "metrics": {
                "today_orders_count": today_count,
                "today_orders_value": 0,
                "to_be_delivered": to_be_delivered,
                "delivered_today": delivered_today,
                "today_earnings": 0,
                "this_month_earnings": 0,
                "lifetime_earnings": 0,
                "cod_to_collect": 0,
                "upi_pending_verification": 0,
                "unread_notifications": unread_notifications,
                "email_configured": is_smtp_configured(),
                "company_email": COMPANY_EMAIL
            }
        })

@app.route("/api/owner/charts", methods=["GET"])
def get_owner_charts():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403

    with get_db() as conn:
        cur = conn.cursor()
        today = datetime.now()

        daily_labels = []
        daily_values = []
        for i in range(29, -1, -1):
            d = today - timedelta(days=i)
            d_str = d.strftime("%Y-%m-%d")
            label = d.strftime("%d %b")
            cur.execute("SELECT COALESCE(SUM(total_amount), 0) as total FROM orders WHERE created_at LIKE ? AND order_status != 'Cancelled'", (f"{d_str}%",))
            amt = round(cur.fetchone()["total"], 2)
            daily_labels.append(label)
            daily_values.append(amt)

        cur.execute("SELECT items_json FROM orders WHERE order_status != 'Cancelled'")
        rows = cur.fetchall()
        product_sales = {}
        for r in rows:
            try:
                items = json.loads(r["items_json"])
                for it in items:
                    name = it.get("name", "Product")
                    qty = it.get("qty", 1)
                    product_sales[name] = product_sales.get(name, 0) + qty
            except Exception:
                pass

        sorted_products = sorted(product_sales.items(), key=lambda x: x[1], reverse=True)[:5]
        top_product_labels = [p[0] for p in sorted_products]
        top_product_values = [p[1] for p in sorted_products]

        return jsonify({
            "success": True,
            "daily_earnings": {"labels": daily_labels, "values": daily_values},
            "top_products": {"labels": top_product_labels, "values": top_product_values}
        })

@app.route("/api/owner/orders", methods=["GET"])
def get_owner_orders():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403

    filter_type = request.args.get("filter_type", "all")
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")
    search = request.args.get("search")

    with get_db() as conn:
        cur = conn.cursor()
        query = "SELECT * FROM orders WHERE 1=1"
        params = []

        today_str = datetime.now().strftime("%Y-%m-%d")
        if filter_type == "today":
            query += " AND created_at LIKE ?"
            params.append(f"{today_str}%")
        elif filter_type == "pending":
            query += " AND order_status IN ('Placed', 'Confirmed', 'Packed', 'Out for Delivery')"
        elif filter_type == "delivered":
            query += " AND order_status = 'Delivered'"
        elif filter_type == "cancelled":
            query += " AND order_status = 'Cancelled'"

        if date_from:
            query += " AND created_at >= ?"
            params.append(f"{date_from} 00:00:00")
        if date_to:
            query += " AND created_at <= ?"
            params.append(f"{date_to} 23:59:59")

        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            query += " AND (LOWER(id) LIKE ? OR LOWER(customer_name) LIKE ? OR customer_mobile LIKE ? OR upi_ref_id LIKE ?)"
            params.extend([term, term, term, term])

        query += " ORDER BY created_at DESC"
        cur.execute(query, params)
        rows = cur.fetchall()

        orders = []
        for r in rows:
            o = dict(r)
            try:
                o["items"] = json.loads(o["items_json"])
            except Exception:
                o["items"] = []
            orders.append(o)

        return jsonify({"success": True, "count": len(orders), "orders": orders})

@app.route("/api/owner/orders/<order_id>/status", methods=["PUT"])
def update_order_status(order_id):
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403

    data = request.get_json(force=True) or {}
    new_status = data.get("status")
    valid_statuses = ["Placed", "Confirmed", "Packed", "Out for Delivery", "Delivered", "Cancelled"]
    if new_status not in valid_statuses:
        return jsonify({"detail": "Invalid status"}), 400

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        order = cur.fetchone()
        if not order:
            return jsonify({"detail": "Order not found"}), 404

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute("UPDATE orders SET order_status = ?, updated_at = ? WHERE id = ?", (new_status, now_str, order_id))

        if new_status == "Delivered":
            if order["payment_mode"] == "COD":
                cur.execute("UPDATE orders SET payment_status = 'Delivered (COD)' WHERE id = ?", (order_id,))
            else:
                cur.execute("UPDATE orders SET payment_status = 'Delivered (Advance Paid)' WHERE id = ?", (order_id,))

        # CUSTOMER STATUS NOTIFICATION:
        if order["user_id"]:
            cur.execute('''
            INSERT INTO notifications (type, title, message, target, target_id, data_json, created_at)
            VALUES ('order_status', ?, ?, 'customer', ?, ?, ?)
            ''', (
                f"Order #{order_id} is now {new_status}!",
                f"Your {COMPANY_SHORT} order #{order_id} status changed to '{new_status}'.",
                str(order["user_id"]),
                json.dumps({"order_id": order_id, "status": new_status}),
                now_str
            ))

        conn.commit()

        # Send Gmail alert to customer when Out for Delivery or Delivered
        order_dict = dict(order)
        order_dict["order_status"] = new_status
        try:
            order_dict["items"] = json.loads(order_dict.get("items_json") or "[]")
        except Exception:
            order_dict["items"] = []
        send_status_email_to_customer(order_dict, new_status)

        wa_text = f"Hello {order['customer_name']}, your {COMPANY_SHORT} order {order_id} status is now: *{new_status}*."
        customer_wa = f"https://api.whatsapp.com/send?phone=91{order['customer_mobile']}&text={urllib.parse.quote(wa_text)}"

        return jsonify({
            "success": True,
            "message": f"Order status updated to {new_status}" + (
                f" (Gmail notification queued for {order_dict.get('customer_email')})"
                if new_status in ("Out for Delivery", "Delivered") and order_dict.get("customer_email")
                else ""
            ),
            "customer_whatsapp_url": customer_wa
        })

@app.route("/api/owner/orders/<order_id>/verify-payment", methods=["PUT"])
def verify_order_payment(order_id):
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403

    data = request.get_json(force=True) or {}
    payment_status = data.get("payment_status", "Verified")
    upi_ref_id = data.get("upi_ref_id")

    with get_db() as conn:
        cur = conn.cursor()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if upi_ref_id:
            cur.execute("UPDATE orders SET payment_status = ?, upi_ref_id = ?, updated_at = ? WHERE id = ?", (payment_status, upi_ref_id, now_str, order_id))
        else:
            cur.execute("UPDATE orders SET payment_status = ?, updated_at = ? WHERE id = ?", (payment_status, now_str, order_id))
        conn.commit()
        return jsonify({"success": True, "message": f"Payment status updated to {payment_status}"})

@app.route("/api/owner/orders/<order_id>/invoice", methods=["GET"])
def get_order_invoice(order_id):
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"detail": "Order not found"}), 404
        order = dict(row)
        try:
            order["items"] = json.loads(order["items_json"])
        except Exception:
            order["items"] = []

        settings = get_all_settings()
        return jsonify({
            "success": True,
            "order": order,
            "business": {
                "name": settings.get("business_name", COMPANY_NAME),
                "tagline": settings.get("business_tagline", COMPANY_TAGLINE),
                "address": settings.get("business_address", COMPANY_ADDRESS),
                "phones": COMPANY_PHONES_STR,
                "email": COMPANY_EMAIL
            }
        })

@app.route("/api/owner/export-orders", methods=["GET"])
def export_orders_csv():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403

    filter_type = request.args.get("filter_type", "all")
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")

    with get_db() as conn:
        cur = conn.cursor()
        query = "SELECT * FROM orders WHERE 1=1"
        params = []
        if filter_type == "today":
            today_str = datetime.now().strftime("%Y-%m-%d")
            query += " AND created_at LIKE ?"
            params.append(f"{today_str}%")
        elif filter_type == "pending":
            query += " AND order_status IN ('Placed', 'Confirmed', 'Packed', 'Out for Delivery')"
        elif filter_type == "delivered":
            query += " AND order_status = 'Delivered'"

        if date_from:
            query += " AND created_at >= ?"
            params.append(f"{date_from} 00:00:00")
        if date_to:
            query += " AND created_at <= ?"
            params.append(f"{date_to} 23:59:59")

        query += " ORDER BY created_at DESC"
        cur.execute(query, params)
        rows = cur.fetchall()

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Order ID", "Date", "Customer Name", "Mobile", "Email", "Address",
            "Notes", "Items Summary", "Payment Mode", "Payment Status", "Order Status"
        ])

        for r in rows:
            try:
                items = json.loads(r["items_json"])
                items_str = "; ".join([f"{it['name']} x {it['qty']} ({it['size']})" for it in items])
            except Exception:
                items_str = ""
            cust_email = r["customer_email"] if "customer_email" in r.keys() else ""

            writer.writerow([
                r["id"], r["created_at"], r["customer_name"], r["customer_mobile"], cust_email or "",
                r["customer_address"], r["delivery_notes"] or "", items_str,
                r["payment_mode"] or "COD", r["payment_status"], r["order_status"]
            ])

        output.seek(0)
        filename = f"SLG_Orders_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return Response(
            output.getvalue().encode("utf-8-sig"),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

@app.route("/api/owner/customers", methods=["GET"])
def get_customers():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute('''
        SELECT u.id, u.username, u.full_name, u.mobile, u.email, u.referral_code, u.wallet_balance, u.created_at,
               COUNT(o.id) as order_count, COALESCE(SUM(o.total_amount), 0) as total_spent
        FROM users u
        LEFT JOIN orders o ON u.id = o.user_id AND o.order_status != 'Cancelled'
        WHERE u.role = 'customer'
        GROUP BY u.id
        ORDER BY total_spent DESC, order_count DESC
        ''')
        customers = [dict(r) for r in cur.fetchall()]
        return jsonify({"success": True, "customers": customers})

@app.route("/api/owner/referrals", methods=["GET"])
def get_referrals():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute('''
        SELECT r.id, r.referrer_user_id, r.referred_user_id, r.referrer_reward, r.friend_reward, r.status, r.order_id, r.created_at, r.completed_at,
               u1.full_name as referrer_name, u1.mobile as referrer_mobile, u1.referral_code,
               u2.full_name as friend_name, u2.mobile as friend_mobile
        FROM referrals r
        JOIN users u1 ON r.referrer_user_id = u1.id
        JOIN users u2 ON r.referred_user_id = u2.id
        ORDER BY r.created_at DESC
        ''')
        referrals = [dict(r) for r in cur.fetchall()]

        cur.execute("SELECT COUNT(*) as total_count, COALESCE(SUM(CASE WHEN status='completed' THEN referrer_reward ELSE 0 END), 0) as total_paid FROM referrals")
        summary = dict(cur.fetchone())
        settings = get_all_settings()

        return jsonify({
            "success": True,
            "referrals": referrals,
            "summary": summary,
            "settings": {
                "referrer_reward": float(settings.get("referrer_reward_amt", "100")),
                "friend_reward": float(settings.get("friend_reward_amt", "50"))
            }
        })

@app.route("/api/owner/referrals/settings", methods=["PUT"])
def update_referral_settings():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    data = request.get_json(force=True) or {}
    ref_amt = str(data.get("referrer_reward_amt", 100))
    friend_amt = str(data.get("friend_reward_amt", 50))
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('referrer_reward_amt', ?)", (ref_amt,))
        cur.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('friend_reward_amt', ?)", (friend_amt,))
        conn.commit()
    return jsonify({"success": True, "message": "Referral reward amounts updated successfully"})

@app.route("/api/owner/notifications", methods=["GET"])
def get_notifications():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM notifications WHERE target = 'owner' ORDER BY created_at DESC LIMIT 30")
        rows = [dict(r) for r in cur.fetchall()]
        return jsonify({"success": True, "notifications": rows})

@app.route("/api/owner/notifications/mark-read", methods=["POST"])
def mark_notifications_read():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("UPDATE notifications SET is_read = 1 WHERE target = 'owner'")
        conn.commit()
    return jsonify({"success": True, "message": "All notifications marked as read"})

@app.route("/api/customer/notifications", methods=["GET"])
def get_customer_notifications():
    user = get_current_user()
    if not user:
        return jsonify({"success": True, "notifications": []})
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM notifications WHERE target = 'customer' AND target_id = ? ORDER BY created_at DESC LIMIT 20", (str(user["id"]),))
        rows = [dict(r) for r in cur.fetchall()]
        return jsonify({"success": True, "notifications": rows})

# ----------------- ENQUIRIES ENDPOINTS -----------------

@app.route("/api/enquiries", methods=["POST"])
def submit_enquiry():
    data = request.get_json(force=True) or {}
    name = data.get("name", "").strip()
    mobile = data.get("mobile", "").strip()
    event_type = data.get("event_type", "")
    event_date = data.get("event_date", "")
    quantity = data.get("quantity", "")
    message = data.get("message", "")

    with get_db() as conn:
        cur = conn.cursor()
        now_str = datetime.now().isoformat()
        cur.execute('''
        INSERT INTO enquiries (name, mobile, event_type, event_date, quantity, message, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 'New', ?)
        ''', (name, mobile, event_type, event_date, quantity, message, now_str))
        enquiry_id = cur.lastrowid

        cur.execute('''
        INSERT INTO notifications (type, title, message, target, target_id, data_json, created_at)
        VALUES ('enquiry', 'New Bulk Order Enquiry', ?, 'owner', '1', ?, ?)
        ''', (
            f"Enquiry from {name} ({mobile}) for {event_type} on {event_date} ({quantity} plates)",
            json.dumps({"enquiry_id": enquiry_id, "name": name, "mobile": mobile}),
            now_str
        ))
        conn.commit()

        msg = f"🌿 New Bulk Enquiry (SLG Eco Plates): {name} ({mobile}) for {event_type} on {event_date}. Quantity: {quantity}. Note: {message}"
        wa_url = f"https://api.whatsapp.com/send?phone=91{PRIMARY_PHONE}&text={urllib.parse.quote(msg)}"

        # Also email company inbox for bulk enquiries
        enq_html = _build_email_wrapper(
            "📩 New Bulk Order Enquiry",
            f"Submitted by {name} (+91 {mobile})",
            f"""
            <div style="background:#FAF8F2;border:1px solid #E5DFD3;border-radius:10px;padding:14px;font-size:13px;line-height:1.7;">
              <div><b>Name:</b> {name}</div>
              <div><b>Mobile:</b> <a href="tel:{mobile}" style="color:#1F6B3A;font-weight:700;">+91 {mobile}</a></div>
              <div><b>Event Type:</b> {event_type}</div>
              <div><b>Event Date:</b> {event_date}</div>
              <div><b>Estimated Quantity:</b> {quantity}</div>
              <div><b>Message:</b> {message or 'None'}</div>
            </div>
            """
        )
        send_email_async(COMPANY_EMAIL, f"Bulk Enquiry from {name} ({event_type}) | SLG Eco Plates", enq_html, msg)

        return jsonify({
            "success": True,
            "message": "Enquiry received! Our team at Sri Lakshmi Ganapathi - Eco Plates will contact you shortly.",
            "owner_whatsapp_url": wa_url
        })

@app.route("/api/owner/enquiries", methods=["GET"])
def get_enquiries():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM enquiries ORDER BY created_at DESC")
        return jsonify({"success": True, "enquiries": [dict(r) for r in cur.fetchall()]})

@app.route("/api/owner/enquiries/<int:enquiry_id>/status", methods=["PUT"])
def update_enquiry_status(enquiry_id):
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    data = request.get_json(force=True) or {}
    status = data.get("status", "Contacted")
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("UPDATE enquiries SET status = ? WHERE id = ?", (status, enquiry_id))
        conn.commit()
    return jsonify({"success": True, "message": "Enquiry status updated"})

# ----------------- SETTINGS ENDPOINTS -----------------

@app.route("/api/settings", methods=["GET"])
def get_public_settings():
    s = get_all_settings()
    return jsonify({
        "success": True,
        "settings": {
            "business_name": s.get("business_name", COMPANY_NAME),
            "business_tagline": s.get("business_tagline", COMPANY_TAGLINE),
            "business_address": s.get("business_address", COMPANY_ADDRESS),
            "business_phones": COMPANY_PHONES_STR,
            "primary_phone": PRIMARY_PHONE,
            "secondary_phone": SECONDARY_PHONE,
            "third_phone": THIRD_PHONE,
            "owner_mobile": PRIMARY_PHONE,
            "company_email": COMPANY_EMAIL,
            "advance_upi_id": s.get("advance_upi_id", ADVANCE_UPI_ID) or ADVANCE_UPI_ID,
            "site_url": SITE_URL,
            "site_domain": SITE_DOMAIN,
            "delivery_coverage": "All India Delivery",
            "cod_city": "Eluru",
            "pack_size_default": 50,
            "opening_hours": s.get("opening_hours", "7:30 AM - 9:00 PM (Monday - Sunday)"),
            "payment_policy": f"COD for Eluru only; Advance payment via UPI ({s.get('advance_upi_id', ADVANCE_UPI_ID) or ADVANCE_UPI_ID}) required for other cities/states after contacting SLG.",
            "prices_hidden": True,
            "email_configured": is_smtp_configured(),
            "email_provider": get_email_provider()
        }
    })

@app.route("/api/owner/settings", methods=["PUT"])
def update_settings():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    data = request.get_json(force=True) or {}
    settings_dict = data.get("settings", {})
    with get_db() as conn:
        cur = conn.cursor()
        for k, v in settings_dict.items():
            val = str(v).strip()
            if k == "advance_upi_id":
                if not val or "@" not in val:
                    return jsonify({"detail": "Please enter a valid UPI ID (e.g. 9849052800-2@ybl)."}), 400
            cur.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (k, val))
        conn.commit()
    return jsonify({"success": True, "message": "Settings updated successfully"})

@app.route("/api/owner/change-password", methods=["POST"])
def change_owner_password():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Owner access required"}), 403
    data = request.get_json(force=True) or {}
    current_pw = data.get("current_password", "")
    new_pw = data.get("new_password", "")

    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],))
        u = cur.fetchone()
        if not check_password_hash(u["password_hash"], current_pw):
            return jsonify({"detail": "Current password is incorrect"}), 400

        if len(new_pw) < 8:
            return jsonify({"detail": "New password must be at least 8 characters"}), 400

        new_hash = generate_password_hash(new_pw)
        cur.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user["id"]))
        conn.commit()
    return jsonify({"success": True, "message": "Owner password changed successfully"})

# ----------------- GMAIL TEST ENDPOINT (TEAM ADMIN) -----------------

@app.route("/api/owner/test-email", methods=["POST"])
def test_email_setup():
    user = get_current_user()
    if not user or user.get("role") != "owner":
        return jsonify({"detail": "Admin access required"}), 403
    if not is_smtp_configured():
        return jsonify({
            "success": False,
            "message": "Email sending is not configured yet on the server. Add SMTP_EMAIL=Slgmanufacturers@gmail.com and SMTP_APP_PASSWORD=<16-char Google App Password> (or BREVO_API_KEY / RESEND_API_KEY for HTTPS sending) in your Render Environment Variables."
        }), 400
    data = request.get_json(force=True) or {}
    to_email = (data.get("email") or COMPANY_EMAIL).strip()
    provider = get_email_provider()
    html = _build_email_wrapper(
        "✅ Gmail Alerts Active!",
        "This is a test notification from Sri Lakshmi Ganapathi - Eco Plates Manufacturers.",
        f"<p style='font-size:13px;'>Your email integration (<b>{provider}</b>) is working properly. New orders and advance UPI UTR submissions will arrive at <b>Slgmanufacturers@gmail.com</b>, and customers will automatically receive emails when orders are <b>Out for Delivery</b> and <b>Delivered</b>.</p>"
    )
    ok = _send_email_sync(to_email, "Test Email | Sri Lakshmi Ganapathi Eco Plates", html, "Your Gmail alerts are active!")
    if ok:
        return jsonify({"success": True, "message": f"Test email sent successfully to {to_email} via {provider}!"})
    return jsonify({"success": False, "message": f"Failed to send test email via {provider}. On Render Free tier, outbound SMTP ports may be blocked — consider setting BREVO_API_KEY or RESEND_API_KEY instead."}), 500

# ----------------- AI SUPPORT CHATBOT & PUBLIC TRACKING -----------------

@app.route("/api/orders/track/<order_id>", methods=["GET"])
def track_order_public(order_id):
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM orders WHERE id = ?", (order_id.strip(),))
        row = cur.fetchone()
        if not row:
            return jsonify({"detail": "Order not found"}), 404
        o = dict(row)
        try:
            o["items"] = json.loads(o["items_json"])
        except Exception:
            o["items"] = []
        return jsonify({"success": True, "order": o})

@app.route("/api/support/chat", methods=["POST"])
def support_chat():
    data = request.get_json(force=True) or {}
    user_msg = (data.get("message") or "").strip()
    language = data.get("language", "en")
    user = get_current_user()

    msg_lower = user_msg.lower()
    reply = ""
    quick_replies = []
    order_data = None

    # Check order tracking intent
    if any(k in msg_lower for k in ["track", "order", "status", "where is", "delivery status", "ఆర్డర్", "స్టేటస్", "slg-"]):
        import re
        order_match = re.search(r"SLG-\d{4}-\d{4}", user_msg.upper())
        target_order_id = order_match.group(0) if order_match else None

        with get_db() as conn:
            cur = conn.cursor()
            if target_order_id:
                cur.execute("SELECT * FROM orders WHERE id = ?", (target_order_id,))
                row = cur.fetchone()
            elif user:
                cur.execute("SELECT * FROM orders WHERE user_id = ? OR customer_mobile = ? ORDER BY created_at DESC LIMIT 1", (user["id"], user["mobile"]))
                row = cur.fetchone()
            else:
                row = None

            if row:
                o = dict(row)
                try:
                    o["items"] = json.loads(o["items_json"])
                except Exception:
                    o["items"] = []
                order_data = o
                items_desc = ", ".join([f"{it['name']} x {it['qty']}" for it in o["items"][:3]])
                if len(o["items"]) > 3:
                    items_desc += f" +{len(o['items'])-3} more"

                pay_display = "Cash on Delivery (COD)" if o.get("payment_mode") == "COD" else f"Advance Payment ({o.get('payment_status')})"
                if language == 'te':
                    reply = f"నమస్తే! మీ ఆర్డర్ #{o['id']} ప్రస్తుతం '{o['order_status']}' స్థితిలో ఉంది.\n\n📦 వస్తువులు: {items_desc}\n💵 చెల్లింపు: {pay_display}\n📍 డెలివరీ: {o['customer_address']}\n\nడెలివరీ బయలుదేరినప్పుడు మరియు చేరినప్పుడు మీ Gmail కు అప్‌డేట్ వస్తుంది!"
                else:
                    reply = f"Hello! Your order #{o['id']} is currently '{o['order_status']}'.\n\n📦 Items: {items_desc}\n💵 Payment: {pay_display}\n📍 Delivery Location: {o['customer_address']}\n\nYou will also receive Gmail updates when your order is Out for Delivery and Delivered!"
            else:
                if user:
                    if language == 'te':
                        reply = "మీ ఖాతాలో ఇప్పటివరకు ఎలాంటి ఆర్డర్లు లేవు. మా అరెకా మరియు ఇస్తరాకుల (లీఫ్ ప్లేట్లు) రకాలను షాపులో చూడండి!"
                    else:
                        reply = "You don't have any active orders right now. Browse our 54 varieties of eco-friendly areca & Isthar Akkulu leaf plates in the shop!"
                else:
                    if language == 'te':
                        reply = "మీ ఆర్డర్ స్థితిని తెలుసుకోవడానికి దయచేసి లాగిన్ అవ్వండి లేదా మీ ఆర్డర్ ఐడీ (ఉదా: SLG-2612-0001) ఇక్కడ టైప్ చేయండి."
                    else:
                        reply = "Please log in to your account to view your live orders, or enter your Order ID (e.g. SLG-2612-0001) to track directly."

        quick_replies = ["View My Orders", "All-India Delivery", "Contact Us"]

    # Check pricing intent
    elif any(k in msg_lower for k in ["price", "cost", "rate", "prize", "how much", "ధర", "రేటు"]):
        if language == 'te':
            reply = "మా వద్ద అన్ని రకాల అరెకా మరియు ఇస్తరాకుల ప్లేట్లు (ప్రతి ప్యాక్‌లో 50 పీసులు) ఉత్తమ ధరలకు అందించబడతాయి!\n\n• ఏలూరు (Eluru) వారికి క్యాష్ ఆన్ డెలివరీ (COD).\n• ఇతర నగరాలు / రాష్ట్రాల వారికి ముందుగా SLG టీమ్‌ను సంప్రదించి ధర & పేమెంట్ నిర్ధారించిన తర్వాతే ఆర్డర్ పంపబడుతుంది.\n\n📞 సంప్రదించండి:\n1) 9849052800 (మొదటి ప్రాధాన్యత)\n2) 8309729149 (రెండవ ప్రాధాన్యత)\n3) 9642677869 (మూడవ ప్రాధాన్యత)\n📧 Gmail: Slgmanufacturers@gmail.com"
        else:
            reply = "We offer flexible, factory-direct custom pricing on all 54 varieties (50 pieces per pack)!\n\n• Eluru orders: Cash on Delivery (COD) available.\n• Other cities/states: Contact our SLG team for pricing & advance payment confirmation before dispatch.\n\n📞 Contact SLG for Best Price:\n1) +91 9849052800 (1st Priority — Always Available)\n2) +91 8309729149 (2nd Priority)\n3) +91 9642677869 (3rd Priority)\n📧 Email: Slgmanufacturers@gmail.com\n🌐 Website: slgeco.com"
        quick_replies = ["Browse All 54 Items", "Bulk Enquiry Form", "Contact Us"]

    # Check wedding / bulk catering / variety intent
    elif any(k in msg_lower for k in ["wedding", "500", "1000", "cater", "bulk", "event", "combo", "function", "leaf", "isthar", "పెళ్లి", "ఫంక్షన్", "బల్క్", "ఇస్తరాకు"]):
        if language == 'te':
            reply = "మా శ్రీ లక్ష్మీ గణపతి - ఎకో ప్లేట్స్ మాన్యుఫ్యాక్చరర్స్ వద్ద వివాహాలు, శుభకార్యాలు మరియు క్యాటరింగ్ కోసం 54 రకాల ప్లేట్లు అందుబాటులో ఉన్నాయి!\n\n• స్క్వేర్ ప్లేట్లు (4\" నుండి 10\" & 7x8\" రెక్టాంగిల్)\n• రౌండ్ & లిప్ ప్లేట్లు (6\" నుండి 12\")\n• బౌల్స్ (2.5\" నుండి 8\" సలాడ్, పిరమిడ్, డీప్ బౌల్స్)\n• ట్రేలు & కంపార్ట్‌మెంట్ ప్లేట్లు (2CP, 3CP, 4CP, 5CP, 6CP, సుషీ ట్రే)\n• హార్ట్ షేప్, ఓవల్ బౌల్ & 6\" అరెకా స్పూన్\n• ఇస్తరాకులు / లీఫ్ ప్లేట్లు (బ్రౌన్ & వైట్ — 10\", 14\", 15\", 16\", 18\" & సిట్టింగ్)\n\nఉత్తమ ధరల కోసం మమ్మల్ని సంప్రదించండి: 9849052800, 8309729149, 9642677869"
        else:
            reply = "Sri Lakshmi Ganapathi - Eco Plates Manufacturers offers 54 varieties of natural areca & stitched leaf plates for weddings, catering & events!\n\n• Square & Rectangle Plates (4\" to 10\", 7x8\" Rectangle)\n• Round & Lip Plates (6\" to 12\")\n• Bowls & Salad Bowls (2.5\" to 8\", Deep, Pyramid)\n• Trays & Sushi Trays (2x4\", 6x9\", 10x14\", 11x13\", 13x3.5\")\n• Assorted & Compartment Plates (Heart, Oval, 2CP/3CP/4CP/5CP/6CP, 6\" Spoon)\n• Isthar Akkulu Leaf Plates (Brown & White — 10\", 14\", 15\", 16\", 18\" incl. Sitting)\n\nContact us directly for custom bulk pricing: 9849052800, 8309729149, 9642677869"
        quick_replies = ["Bulk Enquiry Form", "Browse All 54 Items", "Contact Us"]

    # Check heat/sambar/leak-proof/chemical-free intent
    elif any(k in msg_lower for k in ["leak", "hot", "sambar", "curry", "water", "chemical", "microwave", "safe", "plastic", "ఆకు", "సాంబార్", "నాణ్యత"]):
        if language == 'te':
            reply = "మా శ్రీ లక్ష్మీ గణపతి ఎకో ప్లేట్లు మరియు ఇస్తరాకులు 100% సహజమైనవి:\n\n🌿 ఎటువంటి రసాయనాలు, ప్లాస్టిక్ లేదా మైనం వాడబడవు.\n🔥 వేడి సాంబార్, రసం, కూరలు పోసినా మెత్తబడవు లేదా లీక్ కావు.\n♨️ మైక్రోవేవ్ మరియు ఫ్రీజర్ సేఫ్.\n🌱 వాడిన తర్వాత సహజంగా ఎరువుగా మారిపోతాయి."
        else:
            reply = "Sri Lakshmi Ganapathi eco plates & Isthar Akkulu leaf plates are 100% natural:\n\n🌿 Zero Chemicals & Zero Plastics: No synthetic coatings, glue, or wax.\n🔥 Boiling Hot & Liquid Proof: Holds hot sambar, rasam, biryani, and heavy gravies without leaking.\n♨️ Microwave & Freezer Safe.\n🌱 100% Biodegradable & Compostable."
        quick_replies = ["Browse All 54 Items", "All-India Delivery", "Contact Us"]

    # Check delivery intent
    elif any(k in msg_lower for k in ["delivery", "charge", "india", "eluru", "timing", "ship", "డెలివరీ", "చార్జీలు"]):
        adv_upi = get_setting("advance_upi_id", ADVANCE_UPI_ID) or ADVANCE_UPI_ID
        if language == 'te':
            reply = f"🚚 ఆల్-ఇండియా డెలివరీ (slgeco.com):\n• ఏలూరు (Eluru): క్యాష్ ఆన్ డెలివరీ (COD) అందుబాటులో ఉంది.\n• ఇతర నగరాలు / రాష్ట్రాలు: ముందుగా SLG టీమ్‌ను సంప్రదించి ధర నిర్ధారించిన తర్వాత మా UPI ({adv_upi}) ద్వారా అడ్వాన్స్ పేమెంట్ చేసిన తర్వాతే ఆర్డర్ డిస్పాచ్ చేయబడుతుంది.\n• ఆర్డర్ బయలుదేరినప్పుడు మరియు చేరినప్పుడు మీ Gmail కు అప్‌డేట్ పంపబడుతుంది."
        else:
            reply = f"🚚 Pan-India Doorstep Delivery (slgeco.com):\n• Eluru: Cash on Delivery (COD) is available!\n• Other Cities / Areas / States: Submit your order request, confirm price with SLG team, and pay advance via UPI ({adv_upi}) before dispatch.\n• Automatic Gmail updates when your order is Out for Delivery and Delivered."
        quick_replies = ["Track my order", "Payment options", "Contact Us"]

    # Check payment intent (COD ONLY for Eluru; Advance Payment via UPI 9849052800-2@ybl for other cities/states)
    elif any(k in msg_lower for k in ["payment", "upi", "cod", "cash", "gpay", "phonepe", "paytm", "online", "పేమెంట్", "యూపీఐ"]):
        adv_upi = get_setting("advance_upi_id", ADVANCE_UPI_ID) or ADVANCE_UPI_ID
        if language == 'te':
            reply = f"💵 చెల్లింపు విధానం:\n• ఏలూరు (Eluru) ఆర్డర్లకు మాత్రమే క్యాష్ ఆన్ డెలివరీ (COD) అందుబాటులో ఉంది.\n• ఇతర నగరాలు / పట్టణాలు / రాష్ట్రాల వారికి ముందుగా SLG టీమ్‌ను సంప్రదించి ధర నిర్ధారించిన తర్వాత మా అధికారిక UPI ID ({adv_upi}) కు అడ్వాన్స్ పేమెంట్ చేయండి.\n📞 సంప్రదించండి: 9849052800, 8309729149, 9642677869"
        else:
            reply = f"💵 Payment Policy (SLG — slgeco.com):\n• Cash on Delivery (COD): Available ONLY for Eluru.\n• Other Cities / Areas / States: Contact our SLG team for pricing first, then pay advance via our official UPI ID: {adv_upi} and submit your UTR reference.\n\n📞 Contact SLG: 9849052800 (1st), 8309729149 (2nd), 9642677869 (3rd)"
        quick_replies = ["Browse All 54 Items", "All-India Delivery", "Contact Us"]

    # Check contact us escalation
    elif any(k in msg_lower for k in ["owner", "call", "human", "phone", "contact", "support", "email", "gmail", "number", "నెంబర్", "ఫోన్", "మాట్లాడాలి"]):
        if language == 'te':
            reply = "శ్రీ లక్ష్మీ గణపతి - ఎకో ప్లేట్స్ మాన్యుఫ్యాక్చరర్స్‌ను నేరుగా సంప్రదించండి:\n\n📞 మా నంబర్లు (ప్రాధాన్యత క్రమంలో):\n1) 9849052800 (మొదటి ప్రాధాన్యత — ఎల్లప్పుడూ అందుబాటులో)\n2) 8309729149 (రెండవ ప్రాధాన్యత)\n3) 9642677869 (మూడవ ప్రాధాన్యత)\n📧 Gmail: Slgmanufacturers@gmail.com\n📍 చిరునామా: 8-176, బ్లాక్ 3, సుంకరవారి తోట, మాధేపల్లి రోడ్, ఏలూరు, AP - 534001"
        else:
            reply = "Connect directly with us — Sri Lakshmi Ganapathi Eco Plates Manufacturers:\n\n📞 Our Numbers (Priority Order):\n1) +91 9849052800 (1st Priority — Always Available)\n2) +91 8309729149 (2nd Priority)\n3) +91 9642677869 (3rd Priority)\n📧 Email: Slgmanufacturers@gmail.com\n📍 Unit: 8-176, Block 3, Sunkaravaari Thota, Madhepalli Road, Eluru, AP - 534001"
        quick_replies = ["WhatsApp Us", "Call 9849052800", "Bulk Enquiry Form"]

    # Default friendly assistant greeting
    else:
        if language == 'te':
            reply = "నమస్తే! 🙏 నేను శ్రీ లక్ష్మీ గణపతి - ఎకో ప్లేట్స్ AI సహాయకుడిని. మా 54 రకాల అరెకా & ఇస్తరాకు ప్లేట్లు, ఆర్డర్ ట్రాకింగ్, ఆల్-ఇండియా డెలివరీ లేదా ధరల కోసం మమ్మల్ని అడగవచ్చు. మీకు ఎలా సహాయపడగలను?"
        else:
            reply = "Namaste! 🙏 I am your Sri Lakshmi Ganapathi - Eco Plates Smart Assistant. Ask me about our 54 varieties of areca & Isthar Akkulu leaf plates, live order tracking, Pan-India delivery, Cash on Delivery, or how to contact us for best pricing!"
        quick_replies = ["Track my order", "Contact Us for Price", "All-India Delivery", "Browse All 54 Items", "Bulk Enquiry Form"]

    return jsonify({
        "success": True,
        "reply": reply,
        "quick_replies": quick_replies,
        "order_data": order_data
    })

# ----------------- STATIC & SPA ROUTES -----------------

@app.route("/manifest.json")
def serve_manifest():
    return send_from_directory(STATIC_DIR, "manifest.json", mimetype="application/manifest+json")

@app.route("/sw.js")
def serve_sw():
    return send_from_directory(STATIC_DIR, "sw.js", mimetype="application/javascript")

@app.route("/robots.txt")
def serve_robots():
    robots = (
        "User-agent: *\n"
        "Allow: /\n"
        f"Sitemap: {SITE_URL}/sitemap.xml\n"
    )
    return Response(robots, mimetype="text/plain")

@app.route("/sitemap.xml")
def serve_sitemap():
    today = datetime.now().strftime("%Y-%m-%d")
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{SITE_URL}/</loc>
    <lastmod>{today}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
</urlset>
"""
    return Response(xml, mimetype="application/xml")

@app.after_request
def add_cache_headers(response):
    if request.path.endswith('.html') or request.path.endswith('.js') or request.path == '/' or request.path.endswith('.css'):
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response

@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def serve_spa(path):
    if path != "" and os.path.exists(os.path.join(STATIC_DIR, path)):
        return send_from_directory(STATIC_DIR, path)
    return send_from_directory(STATIC_DIR, "index.html")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port, debug=False)
