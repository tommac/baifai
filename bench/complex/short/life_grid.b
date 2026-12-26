!b life_grid

make_grid(grid)
  need grid and grid[0] "grid cannot be empty"
  need all(grid len(it) == len(grid[0])) "grid rows must have equal lengths"
  need all(join(grid) it in "#.") "grid contains an unknown cell"
  grid

blank_grid(width height)
  need width > 0 and height > 0 "grid dimensions must be positive"
  ["." * width] * height

neighbor_count(grid row column)
  sum(-1..1 r: sum(-1..1 c: (r or c) and grid.get(row + r "").get(column + c "") == "#"))

survives(alive neighbors) = neighbors == 3 or alive and neighbors == 2

step(grid) = map(enumerate(make_grid(grid)) r line: join(map(line c ch: "#" if survives(ch == "#" neighbor_count(grid r c)) else ".")))

run(grid generations)
  history = [make_grid(grid)]
  do generations: history += [step(history[-1])]
  history

population(grid) = count(join(grid) it == "#")

living_cells(grid)
  for r line in enumerate(grid)
    for c ch in line
      if ch == "#": emit (r c)

bounding_box(grid)
  cells = living_cells(grid)
  if not cells: ret none
  (min(cells .0) min(cells .1) max(cells .0) + 1 max(cells .1) + 1)

crop(grid box)
  if box == none: ret ["."]
  top left bottom right = box
  map(grid[top:bottom] it[left:right])

normalize(grid) = crop(grid bounding_box(grid))

place(canvas pattern top left)
  out = make_grid(canvas)
  for r line in enumerate(make_grid(pattern))
    for c ch in line
      if top + r in 0..<len(canvas) and left + c in 0..<len(canvas[0])
        out[top + r][left + c] = ch
  out

detect_period(grid limit)
  seen = {make_grid(grid): 0}
  for g in 1..limit
    grid = step(grid)
    if grid in seen: ret g - seen[grid]
    seen[grid] = g
  none

render_history(history) = join(map(enumerate(history) g grid: "generation {g}\n{join(grid "\n")}") "\n\n")

BLOCK = ["......" ".##..." ".##..." "......"]
BLINKER = ["....." "....." ".###." "....." "....."]
GLIDER = ["......" "..#..." "...#.." ".###.." "......" "......"]
