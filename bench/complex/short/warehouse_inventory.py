from collections import namedtuple
Item = namedtuple("Item", "sku name on_hand reorder_point pack_size")
OrderLine = namedtuple("OrderLine", "sku quantity")
Allocation = namedtuple("Allocation", "sku requested shipped backordered")

def need(ok, message):
    if not ok:
        raise ValueError(message)

def item_map(items):
    for i in items:
        need(i.on_hand >= 0 and i.reorder_point >= 0, "inventory levels cannot be negative")
        need(i.pack_size > 0, "pack size must be positive")
    index = {i.sku: i for i in items}
    need(len(index) == len(items), "duplicate SKU")
    return index

def validate_order(lines):
    need(all(l.quantity > 0 for l in lines), "order quantities must be positive")
    need(len({l.sku for l in lines}) == len(lines), "combine duplicate order lines first")

def allocate_order(items, lines):
    stock = item_map(items)
    validate_order(lines)
    out = []
    for sku, quantity in lines:
        need(sku in stock, f"unknown SKU {sku}")
        shipped = min(quantity, stock[sku].on_hand)
        out.append(Allocation(sku, quantity, shipped, quantity - shipped))
    return out

def stock_after_order(items, lines):
    shipped = {a.sku: a.shipped for a in allocate_order(items, lines)}
    return [(i.sku, i.on_hand - shipped.get(i.sku, 0)) for i in items]

def packs_needed(quantity, pack_size):
    need(quantity >= 0 and pack_size > 0, "invalid pack calculation")
    return (quantity + pack_size - 1) // pack_size

def reorder_plan(items, reserved):
    plan = []
    for i in items:
        shortage = i.reorder_point - i.on_hand + reserved.get(i.sku, 0)
        if shortage > 0:
            packs = packs_needed(shortage, i.pack_size)
            plan.append((i.sku, packs, packs * i.pack_size))
    return plan

def receive_stock(items, deliveries):
    inventory = item_map(items)
    for sku, quantity in deliveries.items():
        need(sku in inventory, f"unknown SKU {sku}")
        need(quantity >= 0, "delivery quantities cannot be negative")
        i = inventory[sku]
        inventory[sku] = i._replace(on_hand=i.on_hand + quantity)
    return [inventory[sku] for sku in sorted(inventory)]

def stock_valuation(items, unit_costs):
    need(all(i.sku in unit_costs for i in items), "missing cost")
    need(all(c >= 0 for c in unit_costs.values()), "unit costs cannot be negative")
    lines = [(i.sku, i.on_hand * unit_costs[i.sku]) for i in items]
    return lines, sum(v for _, v in lines)

def fulfillment_rate(items, lines):
    done = allocate_order(items, lines)
    return sum(a.shipped for a in done), sum(a.requested for a in done)

def inventory_report(items):
    lines = ["SKU | Item | Stock | Target | Pack"]
    for i in items:
        status = "REORDER" if i.on_hand <= i.reorder_point else "OK"
        lines.append(f"{i.sku} | {i.name} | {i.on_hand} {status} | {i.reorder_point} | {i.pack_size}")
    return "\n".join(lines)

STOCK = [Item("A10", "Notebook", 18, 12, 6), Item("B20", "Pencil box", 7, 10, 5), Item("C30", "Ink bottle", 3, 4, 2)]
ORDER = [OrderLine("A10", 8), OrderLine("B20", 9), OrderLine("C30", 2)]
COSTS = {"A10": 325, "B20": 450, "C30": 275}
