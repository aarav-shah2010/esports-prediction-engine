"""Provider fee formulas kept outside the game-probability model.

Fee schedules change independently of the sports model.  These helpers return
an all-in *per-share* fee so a caller can pass the result into
``TransactionCosts(fee_per_share=...)`` for the exact quote being simulated.
They do not fetch fee schedules or place orders.
"""

from __future__ import annotations


def polymarket_taker_fee_per_share(price: float, *, fee_rate: float = 0.03) -> float:
    """Return the documented Polymarket taker fee for one share.

    The protocol formula is ``fee = shares * fee_rate * p * (1-p)``.  The
    default rate is the documented sports rate, but callers must override it
    when the market's current ``feesEnabled``/fee parameters differ.
    """

    price = float(price)
    fee_rate = float(fee_rate)
    if not 0.0 <= price <= 1.0:
        raise ValueError("price must lie in [0, 1]")
    if fee_rate < 0.0:
        raise ValueError("fee_rate must be non-negative")
    return float(fee_rate * price * (1.0 - price))


def explicit_fee_per_share(price: float, *, schedule: dict[float, float]) -> float:
    """Look up a provider-supplied fee schedule without interpolation.

    Exact lookup is deliberate: silently interpolating a schedule can under-
    charge a backtest.  Store the schedule version and use a conservative
    rounded-up schedule in the caller when the provider requires it.
    """

    price = float(price)
    if not 0.0 <= price <= 1.0:
        raise ValueError("price must lie in [0, 1]")
    try:
        fee = float(schedule[price])
    except KeyError as exc:
        raise ValueError("price is missing from the explicit fee schedule") from exc
    if fee < 0.0:
        raise ValueError("schedule fee must be non-negative")
    return fee
