"""Customer promise, outbound finished stock and independent dealer buying."""
from math import ceil

DAY = 86_400
PROMISE_DAYS = 21
SECOND_CHANCE_DAYS = 7
DEALER_INTERVAL = DAY // 4
LATE_CREDIT = .05
DEALER_DISCOUNT = .12
LATE_SERVICE_USD = 150
CANCEL_PROCESSING_USD = 100
YARD_USD_PER_VEHICLE_DAY = 8


def initialize(b, now):
    if "sales" in b:
        return b["sales"]
    for r in b["open_orders"]:
        r["due"] = r["created"] + PROMISE_DAYS * DAY
    sales = dict(started_at=now, last_stock_at=now, last_stock_units=0,
                 next_review=min((r["due"] + 1 for r in b["open_orders"]), default=None),
                 next_dealer_at=(now // DEALER_INTERVAL + 1) * DEALER_INTERVAL,
                 recent_events=[], on_time_units=0, late_units=0, late_delivered_units=0,
                 canceled_units=0, lost_order_value_usd=0, discount_usd=0, dealer_units=0,
                 dealer_revenue_usd=0, holding_cost_usd=0.0, cancellation_cost_usd=0,
                 late_service_usd=0)
    b["sales"] = sales
    return sales


def booked(sales, row):
    review = row["due"] + 1
    current = sales["next_review"]
    sales["next_review"] = min(current, review) if current is not None else review


def _event(sales, now, kind, row, quantity, amount):
    sales["recent_events"].append(dict(time=now, kind=kind, order_id=row.get("id"),
                                       sku=row["sku"], quantity=quantity, amount_usd=amount))
    del sales["recent_events"][:-48]


def review_orders(b, now, seed):
    sales = b["sales"]
    if sales["next_review"] is None or now < sales["next_review"]:
        return
    pending,closed = [],[]
    for row in b["open_orders"]:
        due,qty = row["due"],row["remaining"]
        if now > due and not row.get("missed"):
            row["missed"] = True
            sales["late_units"] += qty
            sales["late_service_usd"] += qty * LATE_SERVICE_USD
            _event(sales,now,"promise_missed",row,qty,qty * LATE_SERVICE_USD)
        # Acceptance of a late delivery is stable for this buyer across replans/restarts.
        accepts_credit = ((int(row["id"]) * 2654435761 + seed) % 100) < 65
        if now > due and (not accepts_credit or now > due + SECOND_CHANCE_DAYS * DAY):
            row.update(status="cancelled",canceled_quantity=qty,canceled_at=now,remaining=0)
            sales["canceled_units"] += qty
            sales["lost_order_value_usd"] += row["unit_price"] * qty
            sales["cancellation_cost_usd"] += CANCEL_PROCESSING_USD * qty
            _event(sales,now,"canceled",row,qty,qty * row["unit_price"])
            closed.append(row)
        else:
            pending.append(row)
    b["open_orders"] = pending
    b["closed_orders"] = (b["closed_orders"] + closed)[-100:]
    sales["next_review"] = min((r["due"] + 1 + (SECOND_CHANCE_DAYS * DAY if r.get("missed") else 0)
                                 for r in pending),default=None)


def finished(stock, ready, has_recipe, models, colors):
    inventory = {}
    for model in models:
        for color in colors:
            sku = f"{model}:{color}:passed"
            count = stock.get(sku,0)
            if has_recipe:
                count = min(count,ready.get(sku,0))
            if count:
                inventory[sku] = count
    return inventory


def settle_storage(sales, now, quantity):
    elapsed = now - sales["last_stock_at"]
    if elapsed > 0:
        sales["holding_cost_usd"] += sales["last_stock_units"] * YARD_USD_PER_VEHICLE_DAY * elapsed / DAY
        sales["last_stock_at"] = now
    sales["last_stock_units"] = quantity


HOUR = 3600


def _add_shipped(window, receipt):
    events = window["events"]
    now = receipt["time"]
    if not events or events[-1][0] != now:
        events.append([now, {}])
    counts = events[-1][1]
    model = receipt["sku"].split(":", 1)[0]
    key = receipt.get("channel", "customer") + "/" + model
    counts[key] = counts.get(key, 0) + receipt["quantity"]


def _shipment_window(b, now):
    window = b.get("shipment_hour")
    if window is None:
        receipts = b.get("recent_shipments", [])
        known_units = sum(r["quantity"] for r in receipts)
        # When the detail ledger rolled over, earlier dispatch seconds cannot be
        # reconstructed. A complete window becomes available once those expire.
        since = b.get("started_at", now)
        if sum(b.get("shipped_by_sku", {}).values()) != known_units:
            since = receipts[0]["time"] if receipts else now
        window = b["shipment_hour"] = {"since": since, "events": []}
        for row in receipts:
            if row["time"] > now - HOUR:
                _add_shipped(window, row)
    events = window["events"]
    if events and events[0][0] <= now - HOUR:
        window["events"] = [e for e in events if e[0] > now - HOUR]
    return window


def _dispatch_pace(b, now):
    window = _shipment_window(b, now)
    observed = min(HOUR, max(0, now-window["since"]))
    models = {"Car": 0, "Truck": 0, "Van": 0}
    customer = dealer = 0
    for _, counts in window["events"]:
        for key, quantity in counts.items():
            channel, model = key.split("/", 1)
            models[model] += quantity
            if channel == "dealer":
                dealer += quantity
            else:
                customer += quantity
    due_units = {}
    for row in b["open_orders"]:
        due_units[row["due"]] = due_units.get(row["due"], 0) + row["remaining"]
    cumulative = limiting_units = overdue = due_now = 0
    required = 0.0
    limiting_deadline = None
    for deadline, units in sorted(due_units.items()):
        cumulative += units
        if deadline < now:
            overdue += units
        elif deadline == now:
            due_now += units
        else:
            rate = HOUR * cumulative / (deadline - now)
            if rate > required:
                required, limiting_deadline, limiting_units = rate, deadline, cumulative
    complete = observed == HOUR
    if not cumulative:
        status = "no_open_orders"
    elif overdue:
        status = "overdue"
    elif due_now:
        status = "due_now"
    elif not complete:
        status = "warming_up"
    else:
        status = "on_pace" if customer >= required else "behind"
    return dict(window_seconds=HOUR, observed_seconds=observed, complete_window=complete,
                total_units=customer+dealer,customer_units=customer,dealer_units=dealer,
                units_by_model=models,total_per_hour=customer+dealer if complete else None,
                customer_per_hour=customer if complete else None,required_customer_per_hour=required,
                status=status, open_units=cumulative, overdue_units=overdue, due_now_units=due_now,
                limiting_deadline=limiting_deadline, limiting_units=limiting_units)


def record(s,b,stock,ready,has_recipe,row,qty,channel,unit_price):
    key,t = row["sku"],s["time"]
    stock[key] -= qty
    if has_recipe:
        ready[key] -= qty
    amount = round(qty * unit_price,2)
    window = _shipment_window(b, t)
    s["shipped"] += qty
    b["revenue"] += amount
    b["shipped_by_sku"][key] = b["shipped_by_sku"].get(key,0) + qty
    ident = row.get("id")
    receipt = dict(channel=channel,order_id=ident,sku=key,quantity=qty,time=t,amount=amount,
                   receipt_id=f"{channel}-{ident if ident is not None else key}-{t}",
                   layout=s.get("layout"),last_passes=dict(s.get("quality_history",{}).get(key,{})))
    history = b.setdefault("recent_shipments",[])
    _add_shipped(window, receipt)
    history.append(receipt)
    del history[:-24]
    return amount


def dispatch(p,s,stock,ready,has_recipe,models,colors):
    b=s["business"]
    sales=initialize(b,s["time"])
    now,seed=s["time"],s.get("seed",0)
    review_orders(b,now,seed)
    available=finished(stock,ready,has_recipe,models,colors)
    if available:
        done=[]
        for row in b["open_orders"]:
            key=row["sku"]
            qty=min(row["remaining"],available.get(key,0))
            if not qty:
                continue
            discounted=bool(row.get("missed"))
            price=row["unit_price"] * (1-LATE_CREDIT if discounted else 1)
            amount=record(s,b,stock,ready,has_recipe,row,qty,"customer",price)
            available[key]-=qty
            row["remaining"]-=qty
            row["shipped"]+=qty
            row["last_shipped_at"]=now
            sales["late_delivered_units" if discounted else "on_time_units"]+=qty
            if discounted:
                sales["discount_usd"]+=row["unit_price"]*qty-amount
            if not row["remaining"]:
                row["status"]="fulfilled"
                done.append(row)
        if done:
            b["closed_orders"]=(b["closed_orders"]+done)[-100:]
            b["open_orders"]=[r for r in b["open_orders"] if r["remaining"]]

    # Dealer visits carry finite, independent SKU demand. A skipped visit cannot
    # be banked or replayed. One six-hour visit quotes one model/paint pairing.
    if now >= sales["next_dealer_at"]:
        slot=now//DEALER_INTERVAL
        sales["next_dealer_at"]=(slot+1)*DEALER_INTERVAL
        model_names=list(models)
        k=(slot*5+seed)%(len(model_names)*len(colors))
        model=model_names[k%len(model_names)]
        key=f"{model}:{colors[k//len(model_names)]}:passed"
        demand=max(0,s.get("controls",{}).get("demand",100))/100 * s.get("market",{}).get("multiplier",1)
        qty=min(available.get(key,0),ceil((1+((slot//12+seed)%3))*demand))
        if qty and p.get("dealer_stock_sales",True):
            row={"sku":key}
            amount=record(s,b,stock,ready,has_recipe,row,qty,"dealer",models[model]*(1-DEALER_DISCOUNT))
            available[key]-=qty
            sales["dealer_units"]+=qty
            sales["dealer_revenue_usd"]+=amount
            sales["discount_usd"]+=models[model]*qty-amount
            _event(sales,now,"dealer_sale",row,qty,amount)
    settle_storage(sales,now,sum(available.values()))


def view(s):
    b=s.get("business",{})
    sales=b.get("sales")
    if not sales:
        return None
    rows=b["open_orders"]
    stock=s.get("stock",{}).get("outbound",{})
    ready=s.get("ready",{}).get("outbound",{})
    has_recipe=any(r["node"]=="outbound" for r in s.get("plan",{}).get("network",{}).get("recipes",[]))
    inventory=finished(stock,ready,has_recipe,("Car","Truck","Van"),("White","Black","Red","Blue"))
    pace = _dispatch_pace(b, s["time"])
    return {**sales, "dispatch_pace":pace, "required_dispatch_per_hour":pace["required_customer_per_hour"],
            "recent_customer_dispatch_per_hour":pace["customer_per_hour"], "promise_days":PROMISE_DAYS,
            "open_units":pace["open_units"], "overdue_units":pace["overdue_units"],
            "next_due":min((r["due"] for r in rows),default=None),
            "finished_stock":inventory,"finished_units":sum(inventory.values()),
            "yard_usd_per_unit_day":YARD_USD_PER_VEHICLE_DAY,"dealer_discount":DEALER_DISCOUNT}
