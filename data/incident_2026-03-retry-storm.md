# Incident 2026-03: Payment Service Retry Storm

**Date:** 2026-03-12 · **Severity:** SEV-2 · **Duration:** 47 minutes

## Summary
The checkout service retried failed calls to the payments service in an unbounded loop with no backoff. When payments slowed down, retries multiplied traffic roughly 20x and took the payments service fully offline.

## Root cause
A `while True` retry loop in `checkout/client.py` retried immediately on any error, with no maximum attempts, no exponential backoff and no jitter.

## Fix
Capped retries at 5 attempts with exponential backoff and jitter. Added a circuit breaker.

## Related ticket
SUPPORT-482: customers reported duplicate charges during the outage.
