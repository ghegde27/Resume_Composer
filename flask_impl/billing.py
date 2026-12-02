import base64
import hmac
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from flask import Blueprint, current_app, flash, g, redirect, request, url_for
from psycopg.rows import dict_row

from adapters.llm import NoRedirect
from flask_impl.ai import ai_configured
from flask_impl.postgres import database
from flask_impl.views import render_view

billing = Blueprint("billing", __name__)
ENDED = {"cancelled", "completed", "expired"}
SYNC_EVENTS = {
    "subscription.authenticated", "subscription.activated", "subscription.charged",
    "subscription.completed", "subscription.updated", "subscription.pending",
    "subscription.halted", "subscription.cancelled", "subscription.paused", "subscription.resumed",
}


class RazorpayError(Exception):
    pass


def billing_configured():
    return bool(
        re.fullmatch(r"[1-9][0-9]{0,8}", current_app.config["RAZORPAY_TOTAL_COUNT"])
        and re.fullmatch(r"plan_[A-Za-z0-9]+", current_app.config["RAZORPAY_PREMIUM_PLAN_ID"])
        and all(current_app.config[key] for key in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"))
    )


def razorpay_request(path, data=None):
    credentials = f"{current_app.config['RAZORPAY_KEY_ID']}:{current_app.config['RAZORPAY_KEY_SECRET']}"
    authorization = base64.b64encode(credentials.encode()).decode("ascii")
    upstream = Request("https://api.razorpay.com/v1/" + path,
                       data=json.dumps(data).encode() if data is not None else None,
                       headers={"Authorization": f"Basic {authorization}", "Content-Type": "application/json"})
    try:
        with build_opener(NoRedirect()).open(upstream, timeout=4) as response:
            result = json.loads(response.read(256 * 1024))
        if isinstance(result, dict):
            return result
    except (URLError, OSError, ValueError) as error:
        raise RazorpayError from error
    raise RazorpayError


def subscription_record(subscription_id=None, lock=False):
    with database().cursor(row_factory=dict_row) as cursor:
        sql = ("SELECT * FROM premium_subscriptions WHERE razorpay_subscription_id = %s"
               if subscription_id else "SELECT * FROM premium_subscriptions WHERE user_id = %s")
        return cursor.execute(sql + (" FOR UPDATE" if lock else ""),
                              (subscription_id or g.user["id"],)).fetchone()


def premium_active(record):
    return bool(record and record["status"] in {"active", "completed"}
                and record["plan_id"] == current_app.config["RAZORPAY_PREMIUM_PLAN_ID"]
                and record["premium_until"] and record["premium_until"] > datetime.now(timezone.utc))


def has_premium():
    return bool(g.get("user") and premium_active(subscription_record()))


def save_subscription(user_id, subscription, previous=None):
    subscription_id = subscription.get("id", "")
    plan_id = subscription.get("plan_id")
    status = subscription.get("status")
    if (not isinstance(subscription_id, str) or not re.fullmatch(r"sub_[A-Za-z0-9]+", subscription_id)
            or (previous and subscription_id != previous["razorpay_subscription_id"]) or not isinstance(plan_id, str)
            or not isinstance(status, str)):
        raise RazorpayError

    paid_count = subscription.get("paid_count") or 0
    total_count = subscription.get("total_count")
    paid_cycle = status == "active" or (status == "completed" and paid_count == total_count)
    period_end = subscription.get("current_end")
    prior_payment = previous and previous["plan_id"] == plan_id
    premium_until = previous["premium_until"] if prior_payment else None
    confirmed_count = previous["paid_count"] if prior_payment else 0
    if paid_cycle and isinstance(paid_count, int) and paid_count > confirmed_count and isinstance(period_end, int):
        premium_until = datetime.fromtimestamp(period_end, timezone.utc)
        confirmed_count = paid_count
    renewal_scheduled = bool(subscription.get("has_scheduled_changes"))
    database().execute("""
        INSERT INTO premium_subscriptions
            (user_id, razorpay_subscription_id, plan_id, status, premium_until, paid_count, renewal_scheduled)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (user_id) DO UPDATE SET razorpay_subscription_id = excluded.razorpay_subscription_id,
           plan_id = excluded.plan_id, status = excluded.status, premium_until = excluded.premium_until,
           paid_count = excluded.paid_count, renewal_scheduled = excluded.renewal_scheduled
    """, (user_id, subscription_id, plan_id, status, premium_until, confirmed_count, renewal_scheduled))


def refresh_subscription(record):
    subscription_id = record["razorpay_subscription_id"]
    subscription = razorpay_request(f"subscriptions/{subscription_id}")
    save_subscription(record["user_id"], subscription, previous=record)
    return subscription


def checkout_redirect(subscription):
    url = subscription.get("short_url") or ""
    try:
        parts = urlsplit(url)
    except ValueError as error:
        raise RazorpayError from error
    if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password
            or not (parts.hostname == "rzp.io" or parts.hostname.endswith(".razorpay.com"))):
        raise RazorpayError
    return redirect(url, code=303)


@billing.get("/premium")
def plan():
    record = subscription_record()
    status = record["status"] if record else None
    return render_view(
        "premium", premium=premium_active(record), subscription_status=status,
        checkout_ready=bool(billing_configured() and ai_configured() and (not status or status in ENDED | {"created"})),
        can_refresh=bool(record and billing_configured()),
        can_cancel=bool(record and billing_configured() and status in {"active", "authenticated"}
                        and not record["renewal_scheduled"]),
        renewal_scheduled=bool(record and record["renewal_scheduled"]),
    )


@billing.post("/premium/checkout")
def checkout():
    if not billing_configured() or not ai_configured():
        flash("Premium checkout is currently unavailable.", "error")
        return redirect(url_for("billing.plan"), code=303)

    record = subscription_record(lock=True)
    if record:
        subscription = refresh_subscription(record)
        status = subscription["status"]
        if status == "created" and subscription["plan_id"] == current_app.config["RAZORPAY_PREMIUM_PLAN_ID"]:
            return checkout_redirect(subscription)
        if status not in ENDED or premium_active(subscription_record()):
            flash("You already have a subscription. Check its status on this page.")
            return redirect(url_for("billing.plan"), code=303)

    subscription = razorpay_request("subscriptions", {
        "plan_id": current_app.config["RAZORPAY_PREMIUM_PLAN_ID"],
        "total_count": int(current_app.config["RAZORPAY_TOTAL_COUNT"]),
        "quantity": 1,
        "customer_notify": False,
        "expire_by": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
    })
    if subscription.get("plan_id") != current_app.config["RAZORPAY_PREMIUM_PLAN_ID"]:
        raise RazorpayError
    response = checkout_redirect(subscription)
    save_subscription(g.user["id"], subscription)
    return response


@billing.post("/premium/refresh")
def refresh():
    record = subscription_record(lock=True)
    if record and billing_configured():
        refresh_subscription(record)
    return redirect(url_for("billing.plan"), code=303)


@billing.post("/premium/cancel")
def cancel():
    record = subscription_record(lock=True)
    if not record or not billing_configured():
        return redirect(url_for("billing.plan"), code=303)
    subscription = refresh_subscription(record)
    if subscription["status"] in {"active", "authenticated"} and not subscription.get("has_scheduled_changes"):
        at_cycle_end = subscription["status"] == "active" and bool(subscription.get("paid_count"))
        if at_cycle_end and subscription.get("remaining_count") == 0:
            flash("Your subscription is in its final billing cycle and will end automatically.")
        else:
            subscription_id = record["razorpay_subscription_id"]
            updated = razorpay_request(f"subscriptions/{subscription_id}/cancel", {"cancel_at_cycle_end": at_cycle_end})
            save_subscription(record["user_id"], updated, previous=subscription_record())
            flash("Your cancellation request was confirmed.")
    return redirect(url_for("billing.plan"), code=303)


@billing.post("/billing/razorpay/webhook")
def webhook():
    if not billing_configured():
        return "", 503
    body = request.get_data()
    signature = request.headers.get("X-Razorpay-Signature", "")
    expected = hmac.digest(current_app.config["RAZORPAY_WEBHOOK_SECRET"].encode(), body, "sha256").hex()
    if not signature.isascii() or not hmac.compare_digest(signature, expected):
        return "", 400
    try:
        event = json.loads(body)
        kind = event["event"]
        if kind not in SYNC_EVENTS:
            return "", 204
        subscription_id = event["payload"]["subscription"]["entity"]["id"]
        if not isinstance(subscription_id, str) or not re.fullmatch(r"sub_[A-Za-z0-9]+", subscription_id):
            return "", 400
    except (ValueError, KeyError, TypeError):
        return "", 400
    record = subscription_record(subscription_id, lock=True)
    if record:
        refresh_subscription(record)
    return "", 204


@billing.errorhandler(RazorpayError)
def razorpay_failure(_error):
    current_app.logger.warning("Razorpay request failed.")
    if request.endpoint == "billing.webhook":
        return "", 503
    return render_view("error", message="The billing service is temporarily unavailable."), 502
