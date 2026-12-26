!b deterministic_maze
SIDES = [(-1 0) (0 1) (1 0) (0 -1)]

make_maze(width height)
  need width > 4 and height > 4 "maze dimensions must be at least five"
  need width % 2 and height % 2 "maze dimensions must be odd"
  open = set([(1 0) (1 1) (height - 2 width - 1)])
  stack = [(1 1)]
  steps = 0
  while stack
    at = stack[-1]
    choices = keep(map(SIDES ((at.0 + .0 at.1 + .1) (at.0 + .0 * 2 at.1 + .1 * 2))) 0 < .1.0 < height and 0 < .1.1 < width and .1 not in open)
    if choices
      door room = choices[(steps + at.0 + at.1) % len(choices)]
      open += door
      open += room
      stack += [room]
      steps += 1
    else: pop(stack)
  map(0..<height r: join(map(0..<width c: " " if (r c) in open else "#")))

entrances(maze) = ((1 0) (len(maze) - 2 len(maze[0]) - 1))
is_open(maze p) = 0 <= p.0 < len(maze) and 0 <= p.1 < len(maze[0]) and maze[p.0][p.1] != "#"
adjacent_open(maze p) = keep(map(SIDES (p.0 + .0 p.1 + .1)) is_open(maze it))

solve_maze(maze)
  start finish = entrances(maze)
  seen = set([start])
  todo = [[start]]
  while todo
    path = pop(todo 0)
    if path[-1] == finish: ret path
    for adjacent_open(maze path[-1])
      if it not in seen
        seen += it
        todo += [path + [it]]
  []

render_solution(maze)
  route = solve_maze(maze)
  for r line in enumerate(maze)
    say join(map(0..<len(line) c: "*" if (r c) in route else line[c]))

dead_ends(maze)
  for r line in enumerate(maze)
    for c x in line
      if x == " " and len(adjacent_open(maze (r c))) == 1: emit (r c)

maze_stats(maze)
  {"width": len(maze[0])
   "height": len(maze)
   "open_cells": sum(maze count(it it == " "))
   "chambers": sum(maze[1::2] count(it[1::2] it == " "))
   "dead_ends": len(dead_ends(maze))
   "solution_steps": len(solve_maze(maze)) - 1}

crop_maze(maze top left bottom right)
  need 0 <= top < bottom <= len(maze) "invalid vertical crop"
  need 0 <= left < right <= len(maze[0]) "invalid horizontal crop"
  map(maze[top:bottom] it[left:right])
