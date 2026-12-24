"""Allocate orders and plan replenishment for a small warehouse."""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Item:
    sku: str
    name: str
    on_hand: int
    reorder_point: int
    pack_size: int


@dataclass(frozen=True)
class OrderLine:
    sku: str
    quantity: int


@dataclass(frozen=True)
class Allocation:
    sku: str
    requested: int
    shipped: int
    backordered: int


def item_map(items):
    """Index items by SKU and validate stock and pack settings."""
    result = {}
    for item in items:
        if item.sku in result:
            raise ValueError("duplicate SKU " + item.sku)
        if item.on_hand < 0 or item.reorder_point < 0:
            raise ValueError("inventory levels cannot be negative")
        if item.pack_size < 1:
            raise ValueError("pack size must be positive")
        result[item.sku] = item
    return result


def validate_order(lines):
    """Reject duplicate and nonpositive order lines."""
    seen = set()
    for line in lines:
        if line.quantity < 1:
            raise ValueError("order quantities must be positive")
        if line.sku in seen:
            raise ValueError("combine duplicate order lines first")
        seen.add(line.sku)


def allocate_order(items, lines):
    """Allocate available stock in order-line order without mutating items."""
    inventory = item_map(items)
    validate_order(lines)
    remaining = {sku: item.on_hand for sku, item in inventory.items()}
    allocations = []
    for line in lines:
        if line.sku not in inventory:
            raise KeyError("unknown SKU " + line.sku)
        shipped = min(line.quantity, remaining[line.sku])
        remaining[line.sku] -= shipped
        allocations.append(Allocation(
            line.sku, line.quantity, shipped, line.quantity - shipped,
        ))
    return tuple(allocations)


def stock_after_order(items, lines):
    """Return the inventory levels left after an allocation."""
    inventory = item_map(items)
    allocations = allocate_order(items, lines)
    shipped = {line.sku: line.shipped for line in allocations}
    return tuple(
        (sku, item.on_hand - shipped.get(sku, 0))
        for sku, item in inventory.items()
    )


def packs_needed(quantity, pack_size):
    """Round a nonnegative quantity up to whole supplier packs."""
    if quantity < 0 or pack_size < 1:
        raise ValueError("invalid pack calculation")
    return (quantity + pack_size - 1) // pack_size


def reorder_plan(items, reserved=None):
    """Plan enough packs to cover reservations and reach reorder targets."""
    plan = []
    reserved = reserved or {}
    for item in items:
        available = item.on_hand - reserved.get(item.sku, 0)
        shortage = item.reorder_point - available
        if shortage > 0:
            packs = packs_needed(shortage, item.pack_size)
            plan.append((item.sku, packs, packs * item.pack_size))
    return tuple(plan)


def receive_stock(items, deliveries):
    """Apply nonnegative deliveries and return updated immutable items."""
    inventory = item_map(items)
    for sku, quantity in deliveries.items():
        if sku not in inventory:
            raise KeyError("unknown SKU " + sku)
        if quantity < 0:
            raise ValueError("delivery quantities cannot be negative")
        inventory[sku] = replace(
            inventory[sku], on_hand=inventory[sku].on_hand + quantity,
        )
    return tuple(inventory[sku] for sku in sorted(inventory))


def stock_valuation(items, unit_costs):
    """Value current stock in integer cents."""
    total = 0
    lines = []
    for item in items:
        if item.sku not in unit_costs:
            raise KeyError("missing cost for " + item.sku)
        cost = unit_costs[item.sku]
        if cost < 0:
            raise ValueError("unit costs cannot be negative")
        value = item.on_hand * cost
        lines.append((item.sku, value))
        total += value
    return tuple(lines), total


def fulfillment_rate(items, lines):
    """Return shipped and requested units as an exact integer pair."""
    allocations = allocate_order(items, lines)
    return (
        sum(line.shipped for line in allocations),
        sum(line.requested for line in allocations),
    )


def inventory_report(items):
    """Format stock status and supplier pack information as text."""
    lines = ["SKU | Item | Stock | Target | Pack"]
    for item in items:
        status = "REORDER" if item.on_hand <= item.reorder_point else "OK"
        lines.append(
            item.sku + " | " + item.name + " | " + str(item.on_hand)
            + " " + status + " | " + str(item.reorder_point)
            + " | " + str(item.pack_size)
        )
    return "\n".join(lines)


STOCK = (
    Item("A10", "Notebook", 18, 12, 6),
    Item("B20", "Pencil box", 7, 10, 5),
    Item("C30", "Ink bottle", 3, 4, 2),
)
ORDER = (
    OrderLine("A10", 8),
    OrderLine("B20", 9),
    OrderLine("C30", 2),
)
COSTS = {"A10": 325, "B20": 450, "C30": 275}

# >>> allocate_order(STOCK, ORDER)
# >>> stock_after_order(STOCK, ORDER)
# >>> reorder_plan(STOCK, {"A10": 8, "B20": 9, "C30": 2})
# >>> receive_stock(STOCK, {"B20": 10, "C30": 4})
# >>> stock_valuation(STOCK, COSTS)
# >>> fulfillment_rate(STOCK, ORDER)
# >>> inventory_report(STOCK)
