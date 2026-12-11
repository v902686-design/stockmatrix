"""Outside alerts: tell the admin when something needs a fix, even when nobody has the app open.

Every channel is optional and switched on by its environment variables (see .env.example):

  Email     ALERT_EMAIL_TO (comma list), ALERT_SMTP_HOST, ALERT_SMTP_PORT (587), ALERT_SMTP_USER, ALERT_SMTP_PASSWORD, ALERT_EMAIL_FROM
            Gmail: host smtp.gmail.com, port 587, user = your address, password = a Google "App password" (not your normal one).
  Telegram  ALERT_TELEGRAM_BOT_TOKEN, ALERT_TELEGRAM_CHAT_ID   (create a bot with @BotFather, send it "hi", read the chat id from getUpdates)
  Webhook   ALERT_WEBHOOK_URL   Slack / Discord / Google Chat / Teams incoming webhook, or an ntfy.sh topic URL (phone push, no account needed)

send() never raises and, by default, delivers in a background thread so a slow mail server cannot hold up a request.
The admin inbox always gets the alert as well; these channels are a copy for when you are away from the app.
"""
import json
import os
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage
from urllib.parse import urlparse

import requests

TIMEOUT = 15
_last = {"at": None, "results": {}}


def _env(k, d=""):
    return (os.environ.get(k) or d).strip()


def channels():
    """Names of the channels that are configured."""
    out = []
    if _env("ALERT_EMAIL_TO") and _env("ALERT_SMTP_HOST"):
        out.append("email")
    if _env("ALERT_TELEGRAM_BOT_TOKEN") and _env("ALERT_TELEGRAM_CHAT_ID"):
        out.append("telegram")
    if _env("ALERT_WEBHOOK_URL"):
        out.append("webhook")
    return out


def _email(subject, text):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = _env("ALERT_EMAIL_FROM") or _env("ALERT_SMTP_USER") or "stockmatrix@localhost"
    msg["To"] = ", ".join(a.strip() for a in _env("ALERT_EMAIL_TO").split(",") if a.strip())
    msg.set_content(text)
    port = int(_env("ALERT_SMTP_PORT", "587"))
    host = _env("ALERT_SMTP_HOST")
    if port == 465:
        s = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT, context=ssl.create_default_context())
    else:
        s = smtplib.SMTP(host, port, timeout=TIMEOUT)
        s.starttls(context=ssl.create_default_context())
    with s:
        if _env("ALERT_SMTP_USER"):
            s.login(_env("ALERT_SMTP_USER"), _env("ALERT_SMTP_PASSWORD"))
        s.send_message(msg)


def _telegram(subject, text):
    tok, chat = _env("ALERT_TELEGRAM_BOT_TOKEN"), _env("ALERT_TELEGRAM_CHAT_ID")
    r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                      json={"chat_id": chat, "text": f"{subject}\n\n{text}"[:4000], "disable_web_page_preview": True}, timeout=TIMEOUT)
    r.raise_for_status()


def webhook_payload(url, subject, text):
    """(kwargs for requests.post) in the shape the receiving service expects."""
    host = (urlparse(url).hostname or "").lower()
    if "ntfy" in host:                                           # ntfy.sh topic: plain body, title in a header -> phone push
        return {"data": text.encode("utf-8"), "headers": {"Title": subject.encode("ascii", "ignore").decode(), "Tags": "warning"}}
    if "discord" in host:
        return {"json": {"content": f"**{subject}**\n{text}"[:1900]}}
    return {"json": {"text": f"*{subject}*\n{text}"}}            # Slack, Google Chat, Teams and most generic receivers


def _webhook(subject, text):
    url = _env("ALERT_WEBHOOK_URL")
    r = requests.post(url, timeout=TIMEOUT, **webhook_payload(url, subject, text))
    r.raise_for_status()


SENDERS = {"email": _email, "telegram": _telegram, "webhook": _webhook}


def _deliver(subject, text):
    results = {}
    for name in channels():
        try:
            SENDERS[name](subject, text)
            results[name] = "sent"
        except Exception as e:                                   # report the failure, never the secret
            results[name] = f"failed: {type(e).__name__}"
    _last.update(at=time.time(), results=results)
    return results


def send(subject, text, sync=False):
    """Deliver to every configured channel.  sync=True waits and returns {channel: 'sent' | 'failed: …'}."""
    subject = f"[StockMatrix] {subject}"
    if not channels():
        return {}
    if sync:
        return _deliver(subject, text)
    threading.Thread(target=_deliver, args=(subject, text), daemon=True, name="notify").start()
    return {c: "queued" for c in channels()}


def last_delivery():
    return dict(_last)


def describe():
    """For the admin screen: what is set up, without any secret."""
    to = [a.strip() for a in _env("ALERT_EMAIL_TO").split(",") if a.strip()]
    hook = _env("ALERT_WEBHOOK_URL")
    return {"channels": channels(),
            "email_to": [a[:2] + "…@" + a.split("@")[-1] if "@" in a else "…" for a in to],
            "webhook_host": urlparse(hook).hostname if hook else None,
            "last": last_delivery()}


if __name__ == "__main__":                                       # python -m stockmatrix.notify  -> send a test message
    print(json.dumps({"configured": channels(), "result": send("Test alert", "If you can read this, StockMatrix alerts reach you.", sync=True)}, indent=2))
