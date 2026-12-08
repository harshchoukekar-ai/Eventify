"""Helpers for creating and validating signed ticket codes."""

import hashlib
import secrets

from flask import current_app
from itsdangerous import BadSignature, URLSafeSerializer


TICKET_SIGNING_SALT = "eventify-e-ticket-v1"


def create_ticket_code(booking_id, event_id, reissued=False):
    """Create a tamper-resistant ticket code and its database lookup hash."""
    payload = {
        "booking_id": booking_id,
        "event_id": event_id,
        "nonce": secrets.token_urlsafe(32),
    }
    if reissued:
        payload["reissued"] = True
    serializer = URLSafeSerializer(
        current_app.config["SECRET_KEY"],
        salt=TICKET_SIGNING_SALT,
    )
    ticket_code = serializer.dumps(payload)
    ticket_hash = hashlib.sha256(ticket_code.encode("utf-8")).hexdigest()
    return ticket_code, ticket_hash


def decode_ticket_code(ticket_code):
    """Decode a signed ticket code and reject malformed payloads."""
    serializer = URLSafeSerializer(
        current_app.config["SECRET_KEY"],
        salt=TICKET_SIGNING_SALT,
    )
    payload = serializer.loads(ticket_code)
    if (
        not isinstance(payload, dict)
        or type(payload.get("booking_id")) is not int
        or type(payload.get("event_id")) is not int
        or not isinstance(payload.get("nonce"), str)
        or len(payload["nonce"]) < 32
        or (
            "reissued" in payload
            and type(payload["reissued"]) is not bool
        )
    ):
        raise BadSignature("Invalid ticket payload.")
    return payload


def hash_ticket_code(ticket_code):
    """Return the database-safe digest used to locate a ticket."""
    return hashlib.sha256(ticket_code.encode("utf-8")).hexdigest()
