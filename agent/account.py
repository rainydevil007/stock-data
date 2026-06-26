"""Simulated account operations: buy, sell, calc."""

import logging
from datetime import datetime

logger = logging.getLogger(__name__)


def buy(models, agent_id: int, code: str, name: str,
        quantity: int, price: float, reason: str) -> bool:
    """Execute a buy order for an agent.

    Returns True if trade executed, False if validation fails.
    """
    acct = models.get_account(agent_id)
    if acct is None:
        logger.error(f"Agent {agent_id} has no account")
        return False

    amount = round(quantity * price, 2)
    if amount > acct["cash"]:
        logger.warning(
            f"Buy rejected: {code} x{quantity} = {amount}, "
            f"cash={acct['cash']:.2f}"
        )
        return False

    new_cash = round(acct["cash"] - amount, 2)

    existing = models.get_position(agent_id, code)
    if existing:
        total_qty = existing["quantity"] + quantity
        total_cost = existing["avg_cost"] * existing["quantity"] + price * quantity
        new_avg_cost = round(total_cost / total_qty, 4)
        models.upsert_position(agent_id, code, name,
                               total_qty, new_avg_cost, price)
    else:
        models.upsert_position(agent_id, code, name,
                               quantity, price, price)

    total_asset = _calc_total_asset(models, agent_id, new_cash)
    models.update_account(agent_id, total_asset, new_cash)
    models.add_trade(agent_id, code, name, "buy", price,
                     quantity, amount, reason)
    logger.info(f"Agent {agent_id} BUY {code} x{quantity} @ {price}: {reason}")
    return True


def sell(models, agent_id: int, code: str, quantity: int,
         price: float, reason: str) -> bool:
    """Execute a sell order for an agent.

    Returns True if trade executed, False if validation fails.
    """
    existing = models.get_position(agent_id, code)
    if existing is None:
        logger.warning(f"Sell rejected: {code} not held by agent {agent_id}")
        return False

    if quantity > existing["quantity"]:
        logger.warning(
            f"Sell rejected: {code} sell {quantity} > held {existing['quantity']}"
        )
        return False

    acct = models.get_account(agent_id)
    amount = round(quantity * price, 2)
    new_cash = round(acct["cash"] + amount, 2)

    remaining = existing["quantity"] - quantity
    if remaining == 0:
        models.delete_position(agent_id, code)
    else:
        models.upsert_position(agent_id, code, existing["name"],
                               remaining, existing["avg_cost"], price)

    total_asset = _calc_total_asset(models, agent_id, new_cash)
    models.update_account(agent_id, total_asset, new_cash)
    models.add_trade(agent_id, code, existing["name"], "sell", price,
                     quantity, amount, reason)
    logger.info(f"Agent {agent_id} SELL {code} x{quantity} @ {price}: {reason}")
    return True


def _calc_total_asset(models, agent_id: int, cash: float) -> float:
    """Calculate total asset = cash + sum(market_value of all positions)."""
    positions = models.get_positions(agent_id)
    pos_value = sum(p["market_value"] for p in positions)
    return round(cash + pos_value, 2)


def update_current_prices(models, agent_id: int, klines: list[dict]):
    """Update current_price of all positions based on latest K-line data.

    klines: list of dicts with 'code' and 'close' fields.
    """
    for k in klines:
        pos = models.get_position(agent_id, k["code"])
        if pos:
            models.upsert_position(
                agent_id, k["code"], pos["name"],
                pos["quantity"], pos["avg_cost"], float(k["close"]),
            )
    acct = models.get_account(agent_id)
    total_asset = _calc_total_asset(models, agent_id, acct["cash"])
    models.update_account(agent_id, total_asset, acct["cash"])
