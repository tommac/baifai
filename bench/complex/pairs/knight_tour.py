"""Solve and inspect knight tours on rectangular-free square boards."""

from collections import deque

MOVES = (
    (-2, -1), (-2, 1), (-1, -2), (-1, 2),
    (1, -2), (1, 2), (2, -1), (2, 1),
)


def inside(size, position):
    """Check whether a zero-based coordinate lies on the board."""
    row, column = position
    return 0 <= row < size and 0 <= column < size


def knight_moves(size, position):
    """Return legal moves in deterministic coordinate order."""
    row, column = position
    result = []
    for dr, dc in MOVES:
        candidate = row + dr, column + dc
        if inside(size, candidate):
            result.append(candidate)
    return tuple(sorted(result))


def is_knight_move(first, second):
    """Check the two-by-one displacement between two squares."""
    row_delta = abs(first[0] - second[0])
    column_delta = abs(first[1] - second[1])
    return sorted((row_delta, column_delta)) == [1, 2]


def square_name(position):
    """Convert zero-based coordinates to algebraic square notation."""
    row, column = position
    return chr(ord("a") + column) + str(row + 1)


def parse_square(name):
    """Convert algebraic notation on boards up to twenty-six columns."""
    if len(name) < 2 or not name[0].isalpha() or not name[1:].isdigit():
        raise ValueError("invalid square " + name)
    column = ord(name[0].lower()) - ord("a")
    row = int(name[1:]) - 1
    if row < 0 or column < 0 or column >= 26:
        raise ValueError("invalid square " + name)
    return row, column


def ordered_moves(size, position, visited):
    """Apply Warnsdorff's rule: visit constrained squares first."""
    choices = [move for move in knight_moves(size, position) if move not in visited]
    return sorted(
        choices,
        key=lambda move: (
            sum(next_move not in visited for next_move in knight_moves(size, move)),
            move,
        ),
    )


def find_tour(size=8, start=(0, 0), node_budget=1000000):
    """Find a full tour by ordered backtracking under a fixed node budget."""
    if size < 1 or not inside(size, start):
        raise ValueError("invalid board or starting square")
    path = [start]
    visited = {start}
    explored = [0]

    def search(position):
        explored[0] += 1
        if explored[0] > node_budget:
            return False
        if len(path) == size * size:
            return True
        for move in ordered_moves(size, position, visited):
            path.append(move)
            visited.add(move)
            if search(move):
                return True
            visited.remove(move)
            path.pop()
        return False

    return tuple(path) if search(start) else ()


def verify_tour(tour, size=8):
    """Verify length, uniqueness, bounds, and every consecutive move."""
    if len(tour) != size * size or len(set(tour)) != len(tour):
        return False
    if any(not inside(size, position) for position in tour):
        return False
    return all(is_knight_move(a, b) for a, b in zip(tour, tour[1:]))


def is_closed_tour(tour):
    """Check whether the last square attacks the first square."""
    return bool(tour) and is_knight_move(tour[-1], tour[0])


def tour_board(tour, size=8):
    """Number board squares according to their visit order."""
    board = [[0 for _ in range(size)] for _ in range(size)]
    for number, (row, column) in enumerate(tour, 1):
        board[row][column] = number
    return tuple(tuple(row) for row in board)


def render_board(board):
    """Align board numbers into fixed-width text cells."""
    if not board or any(len(row) != len(board) for row in board):
        raise ValueError("board must be a nonempty square")
    width = len(str(len(board) * len(board)))
    return "\n".join(
        " ".join(str(number).rjust(width) for number in row)
        for row in board
    )


def accessibility(size):
    """Count legal knight moves from every square."""
    return tuple(
        tuple(len(knight_moves(size, (row, column))) for column in range(size))
        for row in range(size)
    )


def knight_distance(size, start, goal):
    """Find the minimum number of knight moves between two squares."""
    if not inside(size, start) or not inside(size, goal):
        raise ValueError("square lies outside the board")
    queue = deque([(start, 0)])
    seen = {start}
    while queue:
        position, distance = queue.popleft()
        if position == goal:
            return distance
        for move in knight_moves(size, position):
            if move not in seen:
                seen.add(move)
                queue.append((move, distance + 1))
    return None


def algebraic_path(tour):
    """Render a coordinate tour as algebraic square names."""
    return tuple(square_name(position) for position in tour)


# >>> knight_moves(8, parse_square("d4"))
# >>> find_tour(5, (0, 0))
# >>> verify_tour(find_tour(5, (0, 0)), 5)
# >>> tour_board(find_tour(5, (0, 0)), 5)
# >>> accessibility(4)
# >>> knight_distance(8, parse_square("a1"), parse_square("h8"))
# >>> algebraic_path(find_tour(5, (0, 0)))
