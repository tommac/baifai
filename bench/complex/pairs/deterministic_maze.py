"""Build and solve perfect mazes with a deterministic depth-first walk."""

from collections import deque

WALL = "#"
OPEN = " "
PATH = "*"


def validate_size(width, height):
    """Reject dimensions that cannot contain a regular maze grid."""
    if width < 5 or height < 5:
        raise ValueError("maze dimensions must be at least five")
    if width % 2 == 0 or height % 2 == 0:
        raise ValueError("maze dimensions must be odd")


def neighbors(row, column, width, height):
    """Return cells two steps away and the wall between each cell."""
    candidates = (
        (row - 2, column, row - 1, column),
        (row, column + 2, row, column + 1),
        (row + 2, column, row + 1, column),
        (row, column - 2, row, column - 1),
    )
    return tuple(
        item for item in candidates
        if 1 <= item[0] < height - 1 and 1 <= item[1] < width - 1
    )


def make_maze(width, height):
    """Return an immutable maze, carving every reachable chamber exactly once."""
    validate_size(width, height)
    grid = [[WALL for _ in range(width)] for _ in range(height)]
    start = (1, 1)
    grid[1][1] = OPEN
    visited = {start}
    stack = [start]
    steps = 0
    while stack:
        row, column = stack[-1]
        choices = [
            item for item in neighbors(row, column, width, height)
            if (item[0], item[1]) not in visited
        ]
        if not choices:
            stack.pop()
            continue
        choice = choices[(steps + row + column) % len(choices)]
        next_row, next_column, wall_row, wall_column = choice
        grid[wall_row][wall_column] = OPEN
        grid[next_row][next_column] = OPEN
        visited.add((next_row, next_column))
        stack.append((next_row, next_column))
        steps += 1
    grid[1][0] = OPEN
    grid[height - 2][width - 1] = OPEN
    return tuple("".join(row) for row in grid)


def entrances(maze):
    """Locate the two border openings of a maze made by this module."""
    height = len(maze)
    width = len(maze[0])
    return (1, 0), (height - 2, width - 1)


def adjacent_open(maze, position):
    """Yield open orthogonal neighbors in reading order."""
    row, column = position
    for dr, dc in ((-1, 0), (0, 1), (1, 0), (0, -1)):
        nr, nc = row + dr, column + dc
        if 0 <= nr < len(maze) and 0 <= nc < len(maze[0]):
            if maze[nr][nc] != WALL:
                yield nr, nc


def solve_maze(maze):
    """Find a shortest entrance-to-exit route with breadth-first search."""
    start, finish = entrances(maze)
    queue = deque([start])
    previous = {start: None}
    while queue:
        position = queue.popleft()
        if position == finish:
            break
        for neighbor in adjacent_open(maze, position):
            if neighbor not in previous:
                previous[neighbor] = position
                queue.append(neighbor)
    if finish not in previous:
        return ()
    route = []
    position = finish
    while position is not None:
        route.append(position)
        position = previous[position]
    return tuple(reversed(route))


def render_solution(maze, route=None):
    """Overlay a route on the maze and return printable text."""
    if route is None:
        route = solve_maze(maze)
    marked = set(route)
    lines = []
    for row, line in enumerate(maze):
        chars = []
        for column, char in enumerate(line):
            if char == OPEN and (row, column) in marked:
                chars.append(PATH)
            else:
                chars.append(char)
        lines.append("".join(chars))
    return "\n".join(lines)


def dead_ends(maze):
    """Return chambers having only one open passage."""
    result = []
    for row, line in enumerate(maze):
        for column, char in enumerate(line):
            if char == OPEN and len(tuple(adjacent_open(maze, (row, column)))) == 1:
                result.append((row, column))
    return tuple(result)


def maze_stats(maze):
    """Summarize structural properties without modifying the maze."""
    route = solve_maze(maze)
    open_count = sum(line.count(OPEN) for line in maze)
    chamber_count = sum(
        line[row:row + 1].count(OPEN)
        for line in maze[1::2]
        for row in range(1, len(line), 2)
    )
    return {
        "width": len(maze[0]),
        "height": len(maze),
        "open_cells": open_count,
        "chambers": chamber_count,
        "dead_ends": len(dead_ends(maze)),
        "solution_steps": len(route) - 1,
    }


def crop_maze(maze, top, left, bottom, right):
    """Extract a rectangular view, useful for inspecting large mazes."""
    if not (0 <= top < bottom <= len(maze)):
        raise ValueError("invalid vertical crop")
    if not (0 <= left < right <= len(maze[0])):
        raise ValueError("invalid horizontal crop")
    return tuple(line[left:right] for line in maze[top:bottom])


# >>> make_maze(9, 7)
# >>> solve_maze(make_maze(9, 7))
# >>> render_solution(make_maze(9, 7))
# >>> dead_ends(make_maze(9, 7))
# >>> maze_stats(make_maze(11, 9))
# >>> crop_maze(make_maze(11, 9), 0, 0, 5, 7)
