!b knight_tour
MOVES = [(-2 -1) (-2 1) (-1 -2) (-1 2) (1 -2) (1 2) (2 -1) (2 1)]

inside(size p) = 0 <= p.0 < size and 0 <= p.1 < size
knight_moves(size p) = keep(map(MOVES (p.0 + .0 p.1 + .1)) inside(size it))
is_knight_move(a b) = sort([abs(a.0 - b.0) abs(a.1 - b.1)]) == [1 2]
square_name(p) = chr(97 + p.1) + str(p.0 + 1)

parse_square(name)
  need alpha(name[:1]) and digits(name[1:]) and int(name[1:]) > 0 "invalid square {name}"
  (int(name[1:]) - 1 ord(lower(name[0])) - 97)

ordered_moves(size p visited)
  sort(keep(knight_moves(size p) it not in visited) count(knight_moves(size it) it not in visited))

find_tour(size=8 start=(0 0) budget=1000000)
  need size > 0 and inside(size start) "invalid board or starting square"
  todo = [[start]]
  while todo and budget
    path = pop(todo)
    budget -= 1
    if len(path) == size * size: ret path
    todo += map(rev(ordered_moves(size path[-1] path)) path + [it])
  []

verify_tour(tour size=8)
  len(tour) == len(set(tour)) == size * size and all(tour inside(size it)) and all(zip(tour tour[1:]) is_knight_move(.0 .1))

is_closed_tour(tour) = tour and is_knight_move(tour[-1] tour[0])
tour_board(tour size=8) = map(0..<size r: map(0..<size c: find(tour (r c)) + 1))

render_board(board)
  need board and all(board len(it) == len(board)) "board must be a nonempty square"
  width = len(str(len(board) * len(board)))
  for board: say join(map(it pad(str(it) width)) " ")

accessibility(size) = map(0..<size r: map(0..<size c: len(knight_moves(size (r c)))))

knight_distance(size start goal)
  need inside(size start) and inside(size goal) "square lies outside the board"
  edge = set([start])
  seen = edge
  distance = 0
  while edge
    if goal in edge: ret distance
    edge = set(flat(map(edge knight_moves(size it)))) - seen
    seen += edge
    distance += 1
  none

algebraic_path(tour) = map(tour square_name)
