"""Endpoints that n8n calls. There is no sign-in here, so every one of them is
protected by the shared secret and a rate limit (see `n8n_endpoint`).

What gets logged: the time, the caller's address and the outcome. Never the
body, and never the secret.
"""

import functools
import hmac
import json
import logging
import time

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import register

logger = logging.getLogger("ake.api")

SECRET_HEADER = "X-Ake-Secret"
MAX_BODY_BYTES = 1_000_000


def _client_address(request):
    return request.META.get("REMOTE_ADDR", "unknown")


def _count(kind, address):
    """How many of this kind of request the address has made this minute, including this one."""
    key = f"api:{kind}:{address}:{int(time.time() // 60)}"
    cache.add(key, 0, timeout=120)
    try:
        return cache.incr(key)
    except ValueError:
        return 1


def _too_many_failures(address):
    key = f"api:failed:{address}:{int(time.time() // 60)}"
    return (cache.get(key) or 0) >= settings.API_FAILED_ATTEMPTS_PER_MINUTE


def _reply(request, http_status, **body):
    logger.info(
        "api %s from %s -> %s %s",
        request.path,
        _client_address(request),
        http_status,
        body.get("status") or body.get("error_code", ""),
    )
    return JsonResponse(body, status=http_status)


def n8n_endpoint(view):
    """POST only, shared secret required, rate-limited, JSON body of a sensible size."""

    @csrf_exempt
    @require_POST
    @functools.wraps(view)
    def wrapped(request, *args, **kwargs):
        address = _client_address(request)
        if _too_many_failures(address):
            return _reply(
                request, 429, error_code="locked_out", error="Too many failed attempts. Wait."
            )
        if _count("all", address) > settings.API_RATE_LIMIT_PER_MINUTE:
            return _reply(
                request, 429, error_code="rate_limited", error="Too many requests. Slow down."
            )
        expected = settings.N8N_SHARED_SECRET
        if not expected:
            return _reply(
                request,
                503,
                error_code="not_set_up",
                error="The n8n connection isn't set up on this server.",
            )
        supplied = request.headers.get(SECRET_HEADER, "")
        if not hmac.compare_digest(supplied.encode(), expected.encode()):
            _count("failed", address)
            return _reply(
                request, 401, error_code="unauthorised", error="Missing or wrong shared secret."
            )
        if len(request.body) > MAX_BODY_BYTES:
            return _reply(request, 413, error_code="too_large", error="The body is too large.")
        try:
            payload = json.loads(request.body)
        except (ValueError, UnicodeDecodeError):
            return _reply(request, 400, error_code="bad_json", error="The body isn't valid JSON.")
        return view(request, payload, *args, **kwargs)

    wrapped.checks_shared_secret = True
    return wrapped


@n8n_endpoint
def ingest_register_snapshot(request, payload):
    """POST /api/ingest/register-snapshot - one company's register snapshot."""
    try:
        snapshot, created = register.ingest(payload)
    except register.SnapshotRejected as problem:
        return _reply(request, 400, error_code="rejected", error=str(problem))
    return _reply(
        request,
        201 if created else 200,
        status="stored" if created else "already_stored",
        matched_company=snapshot.entity_id is not None,
        fields_not_understood=snapshot.not_understood,
    )


@n8n_endpoint
def filing_result(request, payload):
    """POST /api/filing-result - what the filing workflow reports back for one filing.

    Body: {"filing_id": 12, "outcome": "lodged", "mbie_reference": "...", "fee": "12.34",
    "lodged_at": "2026-12-10T02:30:00Z"}  or  {"filing_id": 12, "outcome": "failed",
    "error": "..."}. Accepted only for a filing whose filing was requested.
    """
    from decimal import Decimal, InvalidOperation

    from django.utils.dateparse import parse_datetime

    from . import filings
    from .models import Filing

    if not isinstance(payload, dict) or not isinstance(payload.get("filing_id"), int):
        return _reply(request, 400, error_code="rejected", error="filing_id is required.")
    filing = Filing.objects.filter(pk=payload["filing_id"]).first()
    if filing is None:
        return _reply(request, 404, error_code="not_found", error="No such filing.")
    outcome = payload.get("outcome")
    reference = payload.get("mbie_reference") or ""
    if (
        filing.status == Filing.Status.LODGED
        and outcome == "lodged"
        and reference
        and reference == filing.mbie_reference
    ):
        return _reply(request, 200, status="already_recorded")
    fee, lodged_at = None, None
    try:
        if payload.get("fee") not in (None, ""):
            fee = Decimal(str(payload["fee"])).quantize(Decimal("0.01"))
        if payload.get("lodged_at"):
            lodged_at = parse_datetime(str(payload["lodged_at"]))
            if lodged_at is None:
                raise ValueError
    except (InvalidOperation, ValueError):
        return _reply(request, 400, error_code="rejected", error="fee or lodged_at is not valid.")
    try:
        filings.apply_filing_result(
            filing,
            outcome=outcome,
            reference=str(reference),
            fee=fee,
            lodged_at=lodged_at,
            error=str(payload.get("error") or ""),
        )
    except filings.FilingRuleError as problem:
        return _reply(request, 409, error_code="not_expected", error=str(problem))
    return _reply(request, 200, status="recorded")
