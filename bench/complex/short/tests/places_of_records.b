b places_of_records
rec Match home away
all(rounds)
  for r fixtures in enumerate(rounds)
    for i m in fixtures: emit (r i m.home m.away)
both(ps)
  for a b in ps: emit a * 10 + b
? all([[Match("a" "b") Match("c" "d")] [Match("e" "f")]]) == [(0 0 "a" "b") (0 1 "c" "d") (1 0 "e" "f")]
? both([(1 2) (3 4)]) == [12 34]
