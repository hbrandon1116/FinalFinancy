"""Idempotency for financial creations (api-contract.md §1.8).

Flow: look up ``(user, key)``; replay on a matching fingerprint, ``409`` on a
different one; otherwise run the operation and insert the *complete* record in
the same atomic transaction. The ``UNIQUE (user, key)`` constraint arbitrates
concurrent requests: the loser rolls back, re-reads the committed record in a
fresh transaction and replays it. Validation errors and 500s are never stored.
"""

import hashlib
import json
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from .exceptions import (
    IdempotencyConflict,
    IdempotencyKeyRequired,
    InvalidIdempotencyKey,
)
from .models import IdempotencyRecord

HEADER = "HTTP_IDEMPOTENCY_KEY"
UNIQUE_CONSTRAINT = "common_idempotency_user_key_uniq"


def parse_idempotency_key(request) -> uuid.UUID:
    raw = request.META.get(HEADER)
    if raw is None or not raw.strip():
        raise IdempotencyKeyRequired()
    try:
        return uuid.UUID(raw.strip())
    except ValueError as exc:
        raise InvalidIdempotencyKey() from exc


def build_fingerprint(request, operation: str) -> str:
    """SHA-256 of method, operation, normalized path and canonical body."""
    body = json.dumps(
        request.data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )
    material = "\n".join(
        [request.method.upper(), operation, request.path.rstrip("/"), body]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _ttl_for_operation(operation: str) -> timedelta | None:
    """Return retention TTL for an operation.

    Policy (approved Fase 5.5):
    - create_subscription_extension: no automatic expiration (None).
    - report_subscription_payment / register_subscription_admin_payment: 365 days.
    - financial movement operations: IDEMPOTENCY_TTL_HOURS (default 24 hours).
    """
    if operation == IdempotencyRecord.OPERATION_SUBSCRIPTION_EXTENSION:
        return None
    if operation in {
        IdempotencyRecord.OPERATION_SUBSCRIPTION_REPORT_PAYMENT,
        IdempotencyRecord.OPERATION_SUBSCRIPTION_ADMIN_PAYMENT,
    }:
        return timedelta(days=365)
    return timedelta(hours=settings.IDEMPOTENCY_TTL_HOURS)


def _expires_at_for_operation(operation: str, now):
    ttl = _ttl_for_operation(operation)
    return None if ttl is None else now + ttl


def _find_record(user, key):
    """Return the live record for ``(user, key)``; purge it if expired."""
    record = IdempotencyRecord.objects.filter(
        user=user, idempotency_key=key
    ).first()
    if record is not None and record.expires_at is not None and record.expires_at <= timezone.now():
        record.delete()
        return None
    return record


def _replay_or_conflict(record, operation, fingerprint):
    if (
        record.operation != operation
        or record.request_fingerprint != fingerprint
    ):
        raise IdempotencyConflict()
    return record.response_status, record.response_body, True


def _is_key_violation(exc: IntegrityError) -> bool:
    diag = getattr(exc.__cause__, "diag", None)
    name = getattr(diag, "constraint_name", None)
    return name == UNIQUE_CONSTRAINT or UNIQUE_CONSTRAINT in str(exc)


def run_idempotent(request, *, user, operation, execute):
    """Run ``execute()`` once per ``(user, Idempotency-Key)``.

    ``execute`` runs inside ``transaction.atomic()`` and must return
    ``(status_code, response_body_dict)``. Returns
    ``(status_code, body, replayed)``.
    """
    key = parse_idempotency_key(request)
    fingerprint = build_fingerprint(request, operation)

    # Two passes: the second only happens after losing a concurrent race.
    for _ in range(2):
        existing = _find_record(user, key)
        if existing is not None:
            return _replay_or_conflict(existing, operation, fingerprint)

        try:
            with transaction.atomic():
                status_code, body = execute()
                now = timezone.now()
                IdempotencyRecord.objects.create(
                    user=user,
                    idempotency_key=key,
                    operation=operation,
                    request_fingerprint=fingerprint,
                    response_status=status_code,
                    response_body=body,
                    expires_at=_expires_at_for_operation(operation, now),
                )
            return status_code, body, False
        except IntegrityError as exc:
            if not _is_key_violation(exc):
                raise
            # Lost the race: the whole transaction rolled back. Loop to read
            # the winner's committed record in a new transaction.
            continue

    existing = _find_record(user, key)
    if existing is not None:
        return _replay_or_conflict(existing, operation, fingerprint)
    raise IntegrityError("No se pudo resolver la clave de idempotencia.")


def purge_expired_records() -> int:
    """Delete expired records (run periodically). Returns rows removed.

    Records with expires_at=NULL are permanent and are never deleted.
    """
    deleted, _ = IdempotencyRecord.objects.filter(
        expires_at__isnull=False,
        expires_at__lte=timezone.now(),
    ).delete()
    return deleted
