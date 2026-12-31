"""Public sign-up page (SMS opt-in) plus the terms and privacy pages it links to.

Signing up records consent only. It does not add the number to ALLOWED_NUMBERS, because
anyone can submit the form and every allowed number spends Claude and Twilio credit.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

import click
from flask import Blueprint, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from .bot import mask
from .config import Config
from .storage import HistoryStore

log = logging.getLogger(__name__)

# Shown next to the checkbox and stored with each sign-up as the record of what was agreed to.
CONSENT_TEXT = (
    "I agree to receive conversational text messages from DumbBot at the number above: "
    "AI-written answers to the questions I text in, and replies to commands like HELP. "
    "Message frequency varies: up to 3 texts for each message I send. "
    "Msg & data rates may apply. Reply HELP for help or STOP to opt out."
)

MAX_FORM_BYTES = 4096


def normalize_us_number(raw: str) -> str | None:
    """E.164 form of a US/Canada number, or None if it isn't one."""
    if not re.fullmatch(r"[0-9\s().+-]+", raw):
        return None
    digits = re.sub(r"[^0-9]", "", raw)
    if len(digits) == 11 and digits[0] == "1":
        digits = digits[1:]
    return f"+1{digits}" if re.fullmatch(r"[2-9][0-9]{2}[2-9][0-9]{6}", digits) else None


def create_signup_blueprint(config: Config, store: HistoryStore) -> Blueprint:
    bp = Blueprint("signup", __name__, cli_group=None)

    @bp.context_processor
    def shared() -> dict[str, object]:
        return {
            "brand_name": config.brand_name,
            "support_email": config.support_email,
            "consent_text": CONSENT_TEXT,
            "history_hours": f"{config.history_ttl_hours:g}",
        }

    @bp.get("/")
    def home() -> Response:
        return redirect(url_for("signup.form"))

    @bp.get("/signup")
    def form() -> str:
        return render_template("signup.html", errors={}, values={})

    @bp.post("/signup")
    def submit() -> Response | tuple[str, int]:
        request.max_content_length = MAX_FORM_BYTES
        values = request.form
        number = normalize_us_number(values.get("phone", "").strip())

        errors = {}
        if number is None:
            errors["phone"] = "Enter a 10-digit US or Canada mobile number."
        if values.get("sms_consent") != "yes":
            errors["sms_consent"] = "Check this box to agree to receive texts from DumbBot."
        if values.get("terms") != "yes":
            errors["terms"] = "Check this box to agree to the Terms of Service and Privacy Policy."
        if errors:
            return render_template("signup.html", errors=errors, values=values), 400

        store.record_signup(number, CONSENT_TEXT)
        log.info("Sign-up recorded for %s", mask(number))
        return redirect(url_for("signup.done"), code=303)

    @bp.get("/signup/done")
    def done() -> str:
        return render_template("signup_done.html")

    @bp.get("/terms")
    def terms() -> str:
        return render_template("terms.html")

    @bp.get("/privacy")
    def privacy() -> str:
        return render_template("privacy.html")

    @bp.cli.command("signups")
    def list_signups() -> None:
        """List recorded sign-ups and whether each number is in ALLOWED_NUMBERS."""
        for number, created_at in store.signups():
            when = datetime.fromtimestamp(created_at, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            status = "allowed" if number in config.allowed_numbers else "pending"
            click.echo(f"{number}  {when}  {status}")

    return bp
