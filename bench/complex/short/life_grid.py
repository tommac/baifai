def need(ok, message):
    if not ok:
        raise ValueError(message)

def make_grid(grid):
    need(grid and grid[0], "grid cannot be empty")
    need(all(len(r) == len(grid[0]) for r in grid), "grid rows must have equal lengths")
    need(set("".join(grid)) <= set("#."), "grid contains an unknown cell")
    return tuple(grid)

def blank_grid(width, height):
    need(width > 0 and height > 0, "grid dimensions must be positive")
    return ("." * width,) * height

def neighbor_count(grid, row, column):
    return sum(grid[r][c] == "#" for r in range(max(row - 1, 0), min(row + 2, len(grid))) for c in range(max(column - 1, 0), min(column + 2, len(grid[0]))) if (r, c) != (row, column))

def survives(alive, neighbors):
    return neighbors == 3 or alive and neighbors == 2

def step(grid):
    return tuple("".join("#" if survives(ch == "#", neighbor_count(grid, r, c)) else "." for c, ch in enumerate(line)) for r, line in enumerate(make_grid(grid)))

def run(grid, generations):
    history = [make_grid(grid)]
    for _ in range(generations):
        history.append(step(history[-1]))
    return history

def population(grid):
    return "".join(grid).count("#")

def living_cells(grid):
    return [(r, c) for r, line in enumerate(grid) for c, ch in enumerate(line) if ch == "#"]

def bounding_box(grid):
    cells = living_cells(grid)
    if not cells:
        return None
    rows = [r for r, _ in cells]
    columns = [c for _, c in cells]
    return min(rows), min(columns), max(rows) + 1, max(columns) + 1

def crop(grid, box):
    if box is None:
        return (".",)
    top, left, bottom, right = box
    return tuple(r[left:right] for r in grid[top:bottom])

def normalize(grid):
    return crop(grid, bounding_box(grid))

def place(canvas, pattern, top, left):
    out = [list(r) for r in make_grid(canvas)]
    for r, line in enumerate(make_grid(pattern)):
        for c, ch in enumerate(line):
            if 0 <= top + r < len(canvas) and 0 <= left + c < len(canvas[0]):
                out[top + r][left + c] = ch
    return tuple("".join(r) for r in out)

def detect_period(grid, limit):
    seen = {make_grid(grid): 0}
    for g in range(1, limit + 1):
        grid = step(grid)
        if grid in seen:
            return g - seen[grid]
        seen[grid] = g

def render_history(history):
    return "\n\n".join(f"generation {g}\n" + "\n".join(grid) for g, grid in enumerate(history))

BLOCK = ("......", ".##...", ".##...", "......")
BLINKER = (".....", ".....", ".###.", ".....", ".....")
GLIDER = ("......", "..#...", "...#..", ".###..", "......", "......")
