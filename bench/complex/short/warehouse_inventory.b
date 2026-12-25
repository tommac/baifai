!b warehouse_inventory
rec Item sku name on_hand reorder_point pack_size
rec OrderLine sku quantity
rec Allocation sku requested shipped backordered

item_map(items)
  for items
    need on_hand >= 0 and reorder_point >= 0 "inventory levels cannot be negative"
    need pack_size > 0 "pack size must be positive"
  need distinct(items sku) "duplicate SKU"
  dict(items sku)

validate_order(lines)
  need all(lines quantity > 0) "order quantities must be positive"
  need distinct(lines sku) "combine duplicate order lines first"

allocate_order(items lines)
  stock = item_map(items)
  validate_order(lines)
  for lines
    need sku in stock "unknown SKU {sku}"
    shipped = min(quantity stock[sku].on_hand)
    emit Allocation(sku quantity shipped quantity - shipped)

stock_after_order(items lines)
  shipped = dict(allocate_order(items lines) sku shipped)
  map(sort(items sku) (sku on_hand - shipped.get(sku 0)))

packs_needed(quantity pack_size)
  need quantity >= 0 and pack_size > 0 "invalid pack calculation"
  (quantity + pack_size - 1) // pack_size

reorder_plan(items reserved)
  for items
    shortage = reorder_point - on_hand + reserved.get(sku 0)
    if shortage > 0
      packs = packs_needed(shortage pack_size)
      emit (sku packs packs * pack_size)

receive_stock(items deliveries)
  inventory = item_map(items)
  for sku quantity in deliveries
    need sku in inventory "unknown SKU {sku}"
    need quantity >= 0 "delivery quantities cannot be negative"
    i = inventory[sku]
    inventory[sku] = Item(sku i.name i.on_hand + quantity i.reorder_point i.pack_size)
  vals(inventory)

stock_valuation(items unit_costs)
  need all(items sku in unit_costs) "missing cost"
  need all(vals(unit_costs) it >= 0) "unit costs cannot be negative"
  lines = map(items (sku on_hand * unit_costs[sku]))
  (lines sum(lines .1))

fulfillment_rate(items lines)
  done = allocate_order(items lines)
  (sum(done shipped) sum(done requested))

inventory_report(items)
  say "SKU | Item | Stock | Target | Pack"
  for items
    status = "REORDER" if on_hand <= reorder_point else "OK"
    say "{sku} | {name} | {on_hand} {status} | {reorder_point} | {pack_size}"

STOCK = [Item("A10" "Notebook" 18 12 6) Item("B20" "Pencil box" 7 10 5) Item("C30" "Ink bottle" 3 4 2)]
ORDER = [OrderLine("A10" 8) OrderLine("B20" 9) OrderLine("C30" 2)]
COSTS = {"A10": 325 "B20": 450 "C30": 275}
