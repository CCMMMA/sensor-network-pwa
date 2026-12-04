"""Outgoing email and the absolute links placed in it."""

import smtplib
from email.message import EmailMessage
from urllib.parse import urlencode

from sensor_network_pwa.log import logger
from sensor_network_pwa.timeutil import utc_now


def queue_email(cfg: dict, store, recipients, subject: str, body_text: str):
    """Add an email to the persistent queue when SMTP is configured."""
    if not cfg.get("smtp_enabled") or not str(cfg.get("smtp_host", "") or "").strip():
        logger.info("SMTP disabled; skipped queued email subject=%s", subject)
        return False
    return store.enqueue_email(recipients, " ".join(str(subject).split()), body_text, utc_now())


def drain_email_queue(cfg: dict, store, deliver=None, now=None):
    """Deliver one rate-limited batch and leave failures queued for retry."""
    deliver = deliver or send_email
    now = now or utc_now()
    batch_size = max(1, min(int(cfg.get("smtp_queue_batch_size", 10)), 100))
    delivered = 0
    for item in store.claim_queued_emails(now, batch_size):
        if deliver(cfg, item["recipients"], item["subject"], item["body_text"]):
            store.finish_queued_email(item["id"], now)
            delivered += 1
        else:
            store.retry_queued_email(item["id"], item["attempts"], "SMTP delivery failed", now)
    return delivered


def send_email(cfg: dict, recipients, subject: str, body_text: str):
    recipients = [r.strip() for r in (recipients or []) if isinstance(r, str) and r.strip()]
    if not recipients:
        return False
    if not cfg.get("smtp_enabled"):
        logger.info("SMTP disabled; skipped email subject=%s recipients=%d", subject, len(recipients))
        return False
    if not str(cfg.get("smtp_host", "") or "").strip():
        logger.info("SMTP host not configured; skipped email subject=%s recipients=%d", subject, len(recipients))
        return False

    try:
        msg = EmailMessage()
        msg["Subject"] = " ".join(str(subject).split())
        msg["From"] = cfg.get("smtp_from", "")
        msg["To"] = ", ".join(recipients)
        msg.set_content(body_text)

        smtp_host = cfg.get("smtp_host", "")
        smtp_port = int(cfg.get("smtp_port", 25))
        with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as smtp:
            if cfg.get("smtp_use_tls", True):
                smtp.starttls()
            if cfg.get("smtp_user"):
                smtp.login(cfg.get("smtp_user", ""), cfg.get("smtp_pass", ""))
            smtp.send_message(msg)
        logger.info("Email sent subject=%s recipients=%d", subject, len(recipients))
        return True
    except Exception as e:
        logger.warning("Email send failed subject=%s recipients=%d err=%s", subject, len(recipients), e)
        return False


EMAIL_BASE_URL_KEY = "email_base_url"


def email_link_base(cfg: dict, store=None) -> str:
    """Public URL that prefixes links in emails.

    Administrators can set it under Administration -> Settings; it falls back to
    `baseUrl`. Pass the store to read the current value from another process.
    """
    value = cfg.get(EMAIL_BASE_URL_KEY)
    if store is not None:
        value = store.get_app_settings((EMAIL_BASE_URL_KEY,)).get(EMAIL_BASE_URL_KEY, value)
    return str(value or "").strip().rstrip("/") or str(cfg.get("base_url") or "")


def compose_external_url(base_url: str, path: str, query=None) -> str:
    root = str(base_url or "").strip().rstrip("/")
    suffix = "/" + str(path or "").lstrip("/")
    out = f"{root}{suffix}" if root else suffix
    if query:
        return f"{out}?{urlencode(query)}"
    return out
