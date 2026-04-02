# ApiService/email_service.py
# ─────────────────────────────────────────────────────────────────────────────
#  Order confirmation email via SMTP.
#
#  Development  : Mailhog (open-source fake SMTP)
#                 docker run -d -p 1025:1025 -p 8025:8025 mailhog/mailhog
#                 View emails at http://localhost:8025
#
#  Production   : Gmail App Password
#                 SMTP_HOST=smtp.gmail.com  SMTP_PORT=587
#                 SMTP_USE_TLS=true
#                 SMTP_USER=you@gmail.com
#                 SMTP_PASSWORD=<16-char app password>
#
#  Any other SMTP provider (Brevo, Mailtrap, Zoho) works the same way —
#  just change the four SMTP_* vars in Config/.env.
# ─────────────────────────────────────────────────────────────────────────────

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from CommonHelper.execute_sp import fetch_one
from Config.app_config import settings

logger = logging.getLogger(__name__)


def get_delivery_contact(order_id: int) -> tuple[str | None, str | None]:
    """
    Email + name from delivery_addresses (saved by /api/order/saveaddress).
    Returns (None, None) if no row yet — caller should fall back.
    """
    row = fetch_one(
        "SELECT email, full_name FROM public.delivery_addresses WHERE order_id = %s",
        (order_id,),
    )
    if not row:
        return None, None
    return row.get("email"), row.get("full_name")


# ── HTML template ─────────────────────────────────────────────────────────────
def _build_html(order_id: int, customer_name: str, items: list[dict],
                grand_total: float, payment_id: str) -> str:
    rows = ""
    for item in items:
        rows += f"""
        <tr>
          <td style="padding:10px 16px;border-bottom:1px solid #f3f4f6;font-size:13px;color:#374151;">
            Product #{item.get('product_id')}
          </td>
          <td style="padding:10px 16px;border-bottom:1px solid #f3f4f6;font-size:13px;color:#374151;text-align:center;">
            {item.get('quantity')}
          </td>
          <td style="padding:10px 16px;border-bottom:1px solid #f3f4f6;font-size:13px;color:#374151;text-align:right;">
            ₹{float(item.get('unit_price', 0)):,.2f}
          </td>
          <td style="padding:10px 16px;border-bottom:1px solid #f3f4f6;font-size:13px;font-weight:700;color:#111827;text-align:right;">
            ₹{float(item.get('total_price', 0)):,.2f}
          </td>
        </tr>"""

    return f"""
<!DOCTYPE html>
<html>
<head><meta charset="UTF-8"></head>
<body style="margin:0;padding:0;background:#f9fafb;font-family:'Helvetica Neue',Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0">
    <tr><td align="center" style="padding:40px 16px;">
      <table width="600" cellpadding="0" cellspacing="0"
             style="background:#fff;border-radius:16px;overflow:hidden;box-shadow:0 4px 24px rgba(0,0,0,0.08);">

        <!-- Header -->
        <tr>
          <td style="background:#111827;padding:28px 32px;">
            <span style="font-size:22px;font-weight:800;color:#fff;letter-spacing:-0.04em;">shopkart</span>
          </td>
        </tr>

        <!-- Success banner -->
        <tr>
          <td style="background:#f0fdf4;border-bottom:2px solid #86efac;padding:24px 32px;text-align:center;">
            <div style="font-size:36px;margin-bottom:8px;">🎉</div>
            <p style="font-size:20px;font-weight:800;color:#111827;margin:0 0 6px;">
              Order Confirmed!
            </p>
            <p style="font-size:13px;color:#6b7280;margin:0;">
              Hi {customer_name}, your order has been placed successfully.
            </p>
          </td>
        </tr>

        <!-- Order details -->
        <tr>
          <td style="padding:24px 32px 0;">
            <table width="100%" cellpadding="0" cellspacing="0">
              <tr>
                <td style="padding:8px 0;font-size:12px;color:#9ca3af;font-weight:600;
                            letter-spacing:0.08em;text-transform:uppercase;">Order ID</td>
                <td style="padding:8px 0;font-size:14px;font-weight:800;color:#111827;
                            text-align:right;">#{order_id}</td>
              </tr>
              <tr>
                <td style="padding:8px 0;font-size:12px;color:#9ca3af;font-weight:600;
                            letter-spacing:0.08em;text-transform:uppercase;">Payment ID</td>
                <td style="padding:8px 0;font-size:13px;color:#374151;text-align:right;">
                  {payment_id or "N/A"}</td>
              </tr>
            </table>
          </td>
        </tr>

        <!-- Items table -->
        <tr>
          <td style="padding:24px 32px 0;">
            <p style="font-size:13px;font-weight:700;color:#111827;margin:0 0 12px;">
              Items Ordered
            </p>
            <table width="100%" cellpadding="0" cellspacing="0"
                   style="border:1.5px solid #f0f0f0;border-radius:10px;overflow:hidden;">
              <thead>
                <tr style="background:#f9fafb;">
                  <th style="padding:10px 16px;font-size:11px;color:#9ca3af;text-align:left;
                              font-weight:700;letter-spacing:0.06em;text-transform:uppercase;">Product</th>
                  <th style="padding:10px 16px;font-size:11px;color:#9ca3af;text-align:center;
                              font-weight:700;letter-spacing:0.06em;text-transform:uppercase;">Qty</th>
                  <th style="padding:10px 16px;font-size:11px;color:#9ca3af;text-align:right;
                              font-weight:700;letter-spacing:0.06em;text-transform:uppercase;">Price</th>
                  <th style="padding:10px 16px;font-size:11px;color:#9ca3af;text-align:right;
                              font-weight:700;letter-spacing:0.06em;text-transform:uppercase;">Total</th>
                </tr>
              </thead>
              <tbody>{rows}</tbody>
            </table>
          </td>
        </tr>

        <!-- Grand total -->
        <tr>
          <td style="padding:16px 32px 0;">
            <table width="100%" cellpadding="0" cellspacing="0"
                   style="background:#f0fdf4;border:1.5px solid #86efac;border-radius:10px;">
              <tr>
                <td style="padding:14px 16px;font-size:15px;font-weight:700;color:#065f46;">
                  Grand Total (incl. taxes)
                </td>
                <td style="padding:14px 16px;font-size:20px;font-weight:800;color:#111827;
                            text-align:right;">
                  ₹{grand_total:,.2f}
                </td>
              </tr>
            </table>
          </td>
        </tr>

        <!-- What's next -->
        <tr>
          <td style="padding:24px 32px 0;">
            <p style="font-size:13px;font-weight:700;color:#111827;margin:0 0 12px;">
              What happens next?
            </p>
            <table cellpadding="0" cellspacing="0">
              {"".join(f'<tr><td style="padding:5px 0;font-size:13px;color:#6b7280;">'
                        f'{"📦" if i==0 else "🚚" if i==1 else "📱"} {t}</td></tr>'
                        for i, t in enumerate([
                            "Your order will be processed within 24 hours.",
                            "Delivery in 3–5 business days.",
                            "Track your order in the Shopkart app.",
                        ]))}
            </table>
          </td>
        </tr>

        <!-- Footer -->
        <tr>
          <td style="padding:28px 32px;border-top:1px solid #f3f4f6;margin-top:24px;">
            <p style="font-size:11px;color:#d1d5db;text-align:center;margin:0;">
              © 2025 Shopkart. This is an automated email — please do not reply.
            </p>
          </td>
        </tr>

      </table>
    </td></tr>
  </table>
</body>
</html>"""


# ── Public function ────────────────────────────────────────────────────────────
def send_order_confirmation(
    to_email:      str,
    customer_name: str,
    order_id:      int,
    items:         list[dict],
    grand_total:   float,
    payment_id:    str = "",
) -> None:
    """
    Send an HTML order confirmation email.

    Parameters
    ----------
    to_email      : recipient email address
    customer_name : shown in the greeting
    order_id      : SQL order id
    items         : list of { product_id, quantity, unit_price, total_price }
    grand_total   : final amount paid (INR)
    payment_id    : Razorpay payment id (optional)
    """
    to_email = (to_email or "").strip()
    if not to_email:
        logger.warning("[Email] Skipping send — empty recipient  order=%s", order_id)
        return

    msg            = MIMEMultipart("alternative")
    msg["Subject"] = f"Order #{order_id} Confirmed — Shopkart"
    msg["From"]    = settings.smtp_from
    msg["To"]      = to_email

    html = _build_html(order_id, customer_name, items, grand_total, payment_id)
    msg.attach(MIMEText(html, "html"))

    try:
        if settings.smtp_use_tls:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port)
            server.ehlo()
            server.starttls()
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
        else:
            # Mailhog / local SMTP — no TLS, no auth
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port)

        server.sendmail(settings.smtp_from, to_email, msg.as_string())
        server.quit()
        logger.info("[Email] Confirmation sent  order=%s  to=%s", order_id, to_email)

    except (smtplib.SMTPException, OSError) as e:
        # Non-fatal — log and continue. Order is already placed.
        # OSError: e.g. connection refused if Mailhog is not running (localhost:1025).
        logger.error("[Email] Failed to send confirmation  order=%s  error=%s", order_id, e)
        print(f"⚠️   Email send failed for order {order_id}: {e}")
