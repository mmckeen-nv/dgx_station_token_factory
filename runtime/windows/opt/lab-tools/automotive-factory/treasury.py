"""Prospective, cash-basis automotive company treasury. Monetary balances are cents."""
import copy
import math
import re

DAY = 86400
MONTH = 30 * DAY
APR = .06
OPENING_CASH = 5_000_000 * 100
OPENING_EQUITY = 20_000_000 * 100
FOUNDERS_SHARES = 1_000_000
MAX_SHARES = 2_000_000
CREDIT_LIMIT = 10_000_000 * 100
RESERVE = 500_000 * 100
OPERATING = ("material_cash", "labor_cash", "utility_cash", "sales_cash")


def cents(dollars):
    if type(dollars) not in (float, int) or not math.isfinite(dollars) or dollars < 0:
        raise ValueError("Amount must be a finite nonnegative USD value")
    return round(dollars * 100)


def marks(state):
    ledger = state["cost_ledger"]
    result = {k: cents(ledger.get(k,0)) for k in ("revenue", *OPERATING)}
    sales = state.get('business',{}).get('sales',{})
    result['sales_cash'] = cents(sales.get('holding_cost_usd',0) + sales.get('cancellation_cost_usd',0) + sales.get('late_service_usd',0))
    return result


def prepare(state, opening_plant_usd=None):
    """Open once against current ledger marks; historical receipts are already settled."""
    if "treasury" not in state:
        opening_plant = OPENING_EQUITY - OPENING_CASH if opening_plant_usd is None else cents(opening_plant_usd)
        state["treasury"] = dict(opening_plant=opening_plant, opened_at=state["time"], cash=OPENING_CASH,
                                 shares=FOUNDERS_SHARES, equity_proceeds=0, capital=0,
                                 sales=0, expense=0, payables=0, interest_paid=0,
                                 marks=marks(state), actions={}, loans=[], next_due=None,
                                 debt_due=0)
    return state["treasury"]


def principal(t):
    return sum(loan["principal"] for loan in t["loans"])


def share_price(t):
    # Simplified book NAV: retained installed assets remain on the books at cost.
    equity = OPENING_CASH + t.get("opening_plant", OPENING_EQUITY - OPENING_CASH) + t["equity_proceeds"] + t["sales"] - t["expense"]
    equity -= t["interest_paid"] + sum(loan["interest_due"] for loan in t["loans"])
    return max(0, round(equity / t["shares"]))


def reserve(t):
    return RESERVE + sum(min(loan["payment"], loan["principal"] +
                             round(loan["principal"] * APR / 12))
                         for loan in t["loans"] if loan["principal"])


def spendable(state):
    """USD available for discretionary investment or supplier receipts."""
    t = prepare(state)
    return max(0, t["cash"] - t["payables"] - t["debt_due"] - reserve(t)) / 100


def operating(state):
    t = prepare(state)
    return not (t["payables"] or t["debt_due"])


def service(t, now):
    if not t["debt_due"] and (t["next_due"] is None or now < t["next_due"]):
        return
    # First clear any overdue amount using newly available cash. Process each
    # successive due date chronologically, including when a saved clock jumps.
    def pay_due():
        if not t["debt_due"] or not t["cash"]:
            return
        for loan in t["loans"]:
            interest = min(t["cash"], loan["interest_due"])
            loan["interest_due"] -= interest
            t["interest_paid"] += interest
            t["cash"] -= interest
            paid = min(t["cash"], loan["principal_due"])
            loan["principal_due"] -= paid
            loan["principal"] -= paid
            t["cash"] -= paid
            t["debt_due"] -= interest + paid
        t["loans"] = [l for l in t["loans"] if l["principal"] or l["interest_due"]]
        t["next_due"] = min((l["next_due"] for l in t["loans"]), default=None)

    pay_due()
    while t["next_due"] is not None and now >= t["next_due"]:
        due = t["next_due"]
        for loan in t["loans"]:
            if loan["next_due"] != due:
                continue
            interest = round(loan["principal"] * APR / 12)
            remaining = loan["principal"] - loan["principal_due"]
            capital = remaining if due >= loan["maturity"] else min(
                remaining, max(0, loan["payment"] - interest))
            loan["interest_due"] += interest
            loan["principal_due"] += capital
            t["debt_due"] += interest + capital
            loan["next_due"] += MONTH
        t["next_due"] = min((l["next_due"] for l in t["loans"]), default=None)
        pay_due()


def pay(t, now):
    amount = min(t["cash"], t["payables"])
    t["payables"] -= amount
    t["cash"] -= amount
    service(t, now)


def settle(state):
    t = prepare(state)
    current = marks(state)
    old = t["marks"]
    if any(current[k] < old.get(k,0) for k in current):
        raise ValueError("Factory operating ledger totals regressed during treasury settlement")
    revenue = current["revenue"] - old["revenue"]
    cost = sum(current[k] - old.get(k,0) for k in OPERATING)
    t["cash"] += revenue
    t["sales"] += revenue
    t["expense"] += cost
    t["payables"] += cost
    t["marks"] = current
    pay(t, state["time"])


def validate_actions(plan):
    actions = plan.get("finance_actions", [])
    if not isinstance(actions, list) or len(actions) > 256:
        raise ValueError("finance_actions must contain at most 256 financing instructions")
    ids = set()
    for action in actions:
        if not isinstance(action, dict):
            raise ValueError("Expected a financing action object")
        aid = action.get("id")
        if not isinstance(aid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", aid) or aid in ids:
            raise ValueError("Financing action IDs must be distinct, 1-64 letters, digits, underscores or dashes")
        ids.add(aid)
        kind = action.get("kind")
        if kind == "loan":
            if set(action) != {"id", "kind", "amount", "months"}:
                raise ValueError("Provide loan id, kind, whole-dollar amount and months")
            if type(action["amount"]) is not int or not 1_000 <= action["amount"] <= CREDIT_LIMIT // 100:
                raise ValueError("Loan must be between $1,000 and $10 million in whole dollars")
            if type(action["months"]) is not int or not 6 <= action["months"] <= 60:
                raise ValueError("Loan term must be 6 to 60 whole months")
        elif kind == "issue_shares":
            if set(action) != {"id", "kind", "shares"} or type(action["shares"]) is not int or action["shares"] < 1:
                raise ValueError("Provide equity id, kind and a positive whole share count")
        else:
            raise ValueError("Financing kind must be loan or issue_shares")
    return actions


def commission(state, plan, capital_usd=0):
    """Atomically admit financing and capex. Caller commits once per accepted layout change."""
    actions = validate_actions(plan)
    capital = cents(capital_usd)
    t = copy.deepcopy(prepare(state))
    now = state["time"]
    for action in actions:
        aid = action["id"]
        if aid in t["actions"]:
            if t["actions"][aid]["terms"] != action:
                raise ValueError("Previously booked financing ID has different terms: " + aid)
            continue
        if len(t["actions"]) >= 4096:
            raise ValueError("Lifetime financing instruction limit reached")
        if action["kind"] == "loan":
            amount = action["amount"] * 100
            if principal(t) + amount > CREDIT_LIMIT or len(t["loans"]) >= 32:
                raise ValueError("Loan exceeds available credit or the 32 active loan limit")
            months = action["months"]
            rate = APR / 12
            payment = round(amount * rate / (1 - (1 + rate) ** -months))
            t["loans"].append(dict(id=aid, principal=amount, principal_due=0, interest_due=0,
                                   payment=payment, next_due=now + MONTH, maturity=now + months * MONTH))
            t["next_due"] = min(l["next_due"] for l in t["loans"])
        else:
            price = share_price(t)
            if not price or t["shares"] + action["shares"] > MAX_SHARES:
                raise ValueError("Share issue exceeds authorization or available equity valuation")
            amount = price * action["shares"]
            t["shares"] += action["shares"]
            t["equity_proceeds"] += amount
        t["cash"] += amount
        t["actions"][aid] = dict(terms=dict(action), at=now, proceeds=amount)
    pay(t, now)
    if capital and (t["payables"] or t["debt_due"] or t["cash"] - capital < reserve(t)):
        raise ValueError("Station investment exceeds available cash after working capital and loan reserves")
    t["cash"] -= capital
    t["capital"] += capital
    state["treasury"] = t


def view(state):
    t = prepare(state)
    return dict(as_of=state["time"], currency="USD", cash=t["cash"]/100,
                available_to_spend=spendable(state), reserve=reserve(t)/100,
                operating_payables=t["payables"]/100, debt_due=t["debt_due"]/100,
                debt_principal=principal(t)/100, remaining_credit=(CREDIT_LIMIT-principal(t))/100,
                apr=APR, next_payment_at=t["next_due"], interest_paid=t["interest_paid"]/100,
                shares_outstanding=t["shares"], authorized_shares=MAX_SHARES,
                founder_ownership=FOUNDERS_SHARES/t["shares"], issue_price=share_price(t)/100,
                opening_cash=OPENING_CASH/100, opening_plant_assets=t.get("opening_plant", OPENING_EQUITY - OPENING_CASH)/100,
                capital_spent=t["capital"]/100, equity_raised=t["equity_proceeds"]/100,
                operating=operating(state),
                loans=[dict(id=l["id"], outstanding=l["principal"]/100, payment=l["payment"]/100,
                            next_due=l["next_due"], maturity=l["maturity"]) for l in t["loans"]],
                recent_financing=[dict(**row["terms"], at=row["at"], proceeds=row["proceeds"]/100)
                                  for row in list(t["actions"].values())[-8:]])
