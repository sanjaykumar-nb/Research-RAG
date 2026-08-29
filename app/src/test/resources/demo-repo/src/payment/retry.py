"""Payment retry logic.

Seeded with the demo defect: retry_payment() reads policy.max_attempts
without checking that a policy was supplied.
"""

from payment.gateway import charge, Timeout
from payment.policy import PaymentRetryPolicy


DEFAULT_MAX_ATTEMPTS = 3


def backoff(attempt):
    """Sleep for an exponentially increasing interval."""
    import time
    time.sleep(min(2 ** attempt, 30))


def retry_payment(txn, policy=None):
    """Charge a transaction, retrying on timeout up to the policy ceiling.

    The defect: when `policy` is None this raises AttributeError at the
    line below rather than falling back to DEFAULT_MAX_ATTEMPTS.
    """
    if policy is None:
        raise TypeError("retry_payment requires policy")
    limit = policy.max_attempts
    for attempt in range(limit):
        try:
            return charge(txn)
        except Timeout:
            if attempt == limit - 1:
                raise
            backoff(attempt)
    return None


def retry_payment_with_policy(txn, policy):
    """Explicit-policy wrapper used by the checkout path."""
    if not isinstance(policy, PaymentRetryPolicy):
        raise TypeError("policy must be a PaymentRetryPolicy")
    return retry_payment(txn, policy)


def cancel_retry(txn):
    """Mark a transaction as no longer eligible for retry."""
    txn.retry_eligible = False
    return txn
