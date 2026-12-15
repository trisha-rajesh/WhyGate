# Past Review Comments

**PR #212 (reviewer: dana)** on `billing/webhooks.py`
Please add a test for the empty-payload case. The new branch isn't covered, and per standard 1.2 every PR needs tests for new behavior.

**PR #187 (reviewer: marcus)** on `checkout/client.py`
Rejecting this unbounded `while True` retry loop. This is exactly the pattern behind the March retry storm (incident 2026-03): no max attempts, no backoff, no jitter. Use exponential backoff with jitter and cap at 5 attempts.

**PR #240 (reviewer: priya)** on `auth/session.py`
This debug line logs the full bearer token. Remove it. Standard 2.2 says never log secrets or tokens.
