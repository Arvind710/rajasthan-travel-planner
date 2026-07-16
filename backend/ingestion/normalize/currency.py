"""EC-E-10: same-hotel prices scraped in different currencies must be
normalized for comparison, and a currency-undeclared price can't be trusted
at all. Rows are never averaged across currencies/sources -- a real
discrepancy is logged as a conflict and the winner is still decided by
merge_records's tier/recency precedence."""

import logging

logger = logging.getLogger(__name__)

# Illustrative, occasionally-refreshed conversion rates -- good enough for
# flagging order-of-magnitude discrepancies, not for financial accuracy.
RATES_TO_INR = {"INR": 1.0, "USD": 83.0, "EUR": 90.0, "GBP": 105.0}

CONFLICT_RATIO_THRESHOLD = 50.0


def normalize_price_currency(data: dict) -> dict:
    """A row carrying a price without a declared currency can't be trusted
    -- quarantine it rather than assuming a currency."""
    if data.get("price_amount") is not None and not data.get("price_currency"):
        return {**data, "quarantined": True}
    return data


def to_inr(amount: float, currency: str) -> float | None:
    rate = RATES_TO_INR.get(currency.upper())
    return None if rate is None else amount * rate


def check_price_conflict(existing: dict, new: dict) -> str | None:
    """Returns a conflict message (and logs it) if the two records' prices,
    normalized to INR, disagree by >= 50x -- e.g. a same-hotel USD vs INR
    mislabel. Returns None if there's nothing to compare or no discrepancy."""
    e_amt, e_cur = existing.get("price_amount"), existing.get("price_currency")
    n_amt, n_cur = new.get("price_amount"), new.get("price_currency")
    if e_amt is None or n_amt is None or not e_cur or not n_cur:
        return None

    e_inr, n_inr = to_inr(e_amt, e_cur), to_inr(n_amt, n_cur)
    if not e_inr or not n_inr:
        return None

    ratio = max(e_inr, n_inr) / min(e_inr, n_inr)
    if ratio < CONFLICT_RATIO_THRESHOLD:
        return None

    name = new.get("name") or existing.get("name")
    msg = (
        f"price_conflict name={name!r} a={e_amt}{e_cur}(~{e_inr:.0f} INR) "
        f"b={n_amt}{n_cur}(~{n_inr:.0f} INR) ratio={ratio:.1f}x"
    )
    logger.warning(msg)
    return msg
