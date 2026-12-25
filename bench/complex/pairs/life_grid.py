"""Conway-style cellular automata on finite, immutable text grids."""

ALIVE = "#"
DEAD = "."


def make_grid(rows):
    """Validate and normalize a rectangular grid made of dots and hashes."""
    grid = tuple(rows)
    if not grid or not grid[0]:
        raise ValueError("grid cannot be empty")
    width = len(grid[0])
    if any(len(row) != width for row in grid):
        raise ValueError("grid rows must have equal lengths")
    if any(char not in (ALIVE, DEAD) for row in grid for char in row):
        raise ValueError("grid contains an unknown cell")
    return grid


def blank_grid(width, height):
    """Return an empty rectangular grid."""
    if width < 1 or height < 1:
        raise ValueError("grid dimensions must be positive")
    return tuple(DEAD * width for _ in range(height))


def neighbor_count(grid, row, column):
    """Count living cells in the eight surrounding positions."""
    total = 0
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            nr, nc = row + dr, column + dc
            if 0 <= nr < len(grid) and 0 <= nc < len(grid[0]):
                total += grid[nr][nc] == ALIVE
    return total


def survives(is_alive, neighbors):
    """Apply the standard birth and survival rules to one cell."""
    return neighbors == 3 or (is_alive and neighbors == 2)


def step(grid):
    """Advance the complete grid by one generation."""
    grid = make_grid(grid)
    output = []
    for row, line in enumerate(grid):
        next_line = []
        for column, char in enumerate(line):
            living = survives(char == ALIVE, neighbor_count(grid, row, column))
            next_line.append(ALIVE if living else DEAD)
        output.append("".join(next_line))
    return tuple(output)


def run(grid, generations):
    """Return a history including the initial and final generations."""
    history = [make_grid(grid)]
    for _ in range(generations):
        history.append(step(history[-1]))
    return tuple(history)


def population(grid):
    """Count all living cells."""
    return sum(row.count(ALIVE) for row in grid)


def living_cells(grid):
    """List living coordinates in reading order."""
    return tuple(
        (row, column)
        for row, line in enumerate(grid)
        for column, char in enumerate(line)
        if char == ALIVE
    )


def bounding_box(grid):
    """Return top, left, bottom, and right bounds around living cells."""
    cells = living_cells(grid)
    if not cells:
        return None
    rows = [cell[0] for cell in cells]
    columns = [cell[1] for cell in cells]
    return min(rows), min(columns), max(rows) + 1, max(columns) + 1


def crop(grid, box):
    """Crop to a bounding box, accepting None for an empty one-cell grid."""
    if box is None:
        return (DEAD,)
    top, left, bottom, right = box
    return tuple(row[left:right] for row in grid[top:bottom])


def normalize(grid):
    """Remove blank borders so patterns can be compared by shape."""
    return crop(grid, bounding_box(grid))


def place(canvas, pattern, top, left):
    """Overlay a pattern without wrapping or changing the canvas size."""
    canvas = make_grid(canvas)
    pattern = make_grid(pattern)
    mutable = [list(row) for row in canvas]
    for row, line in enumerate(pattern):
        for column, char in enumerate(line):
            nr, nc = top + row, left + column
            if 0 <= nr < len(canvas) and 0 <= nc < len(canvas[0]):
                mutable[nr][nc] = char
    return tuple("".join(row) for row in mutable)


def detect_period(grid, limit):
    """Find a repeat within a fixed number of generations."""
    history = [make_grid(grid)]
    seen = {history[0]: 0}
    for generation in range(1, limit + 1):
        current = step(history[-1])
        if current in seen:
            return generation - seen[current]
        seen[current] = generation
        history.append(current)
    return None


def render_history(history):
    """Separate generations with labeled headers for readable inspection."""
    sections = []
    for generation, grid in enumerate(history):
        sections.append("generation " + str(generation) + "\n" + "\n".join(grid))
    return "\n\n".join(sections)


BLOCK = (
    "......",
    ".##...",
    ".##...",
    "......",
)
BLINKER = (
    ".....",
    ".....",
    ".###.",
    ".....",
    ".....",
)
GLIDER = (
    "......",
    "..#...",
    "...#..",
    ".###..",
    "......",
    "......",
)

# >>> step(BLOCK)
# >>> run(BLINKER, 2)
# >>> population(GLIDER)
# >>> bounding_box(GLIDER)
# >>> detect_period(BLINKER, 5)
# >>> render_history(run(BLINKER, 1))
