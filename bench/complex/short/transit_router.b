!b transit_router
rec Ride line origin destination minutes
rec Journey origin destination minutes rides

departures(rides)
  for rides
    need minutes > 0 "every ride must take at least one minute"
    need origin != destination "a ride must connect different stops"
    need line and origin and destination "line and stop names cannot be empty"
  group(rides origin)

stops(rides) = sort(set(map(rides origin) + map(rides destination)))
cost(path quick) = sum(path minutes) if quick else len(path)

routes(rides origin quick)
  index = departures(rides)
  best = {origin: []}
  todo = [origin]
  while todo
    stop = pop(todo 0)
    for ride in index.get(stop [])
      path = best[stop] + [ride]
      to = ride.destination
      if to not in best or cost(path quick) < cost(best[to] quick)
        best[to] = path
        todo += [to]
  best

journey(rides origin destination quick)
  best = routes(rides origin quick)
  if destination not in best: ret none
  path = best[destination]
  Journey(origin destination sum(path minutes) path)

shortest_journey(rides origin destination) = journey(rides origin destination true)
fewest_rides(rides origin destination) = journey(rides origin destination false)

reachable_stops(rides origin maximum)
  need maximum >= 0 "travel budget cannot be negative"
  sort(keep(map(pairs(routes(rides origin true)) (.0 sum(.1 minutes))) .1 <= maximum) .1)

line_changes(j) = none if j == none else count(zip(j.rides j.rides[1:]) .0.line != .1.line)

journey_legs(j)
  legs = []
  if j != none
    for j.rides
      if legs and legs[-1].0 == line
        legs[-1].2 = destination
        legs[-1].3 += minutes
        legs[-1].4 += 1
      else: legs.append((line origin destination minutes 1))
  legs

describe_journey(j)
  if j == none: ret "No journey available"
  say "{j.origin} to {j.destination}"
  say "Total: {j.minutes} minutes"
  for journey_legs(j)
    say "{.0}: {.1} -> {.2} ({.4} rides, {.3} minutes)"

direct_services(rides a b) = sort(keep(rides origin == a and destination == b) minutes line)

NETWORK = [
  Ride("Blue" "Harbor" "Old Town" 4)
  Ride("Blue" "Old Town" "Central" 5)
  Ride("Red" "Central" "Museum" 3)
  Ride("Green" "Harbor" "Market" 6)
  Ride("Green" "Market" "Central" 4)
  Ride("Red" "Central" "University" 2)
  Ride("Red" "University" "Museum" 4)
  Ride("Yellow" "Old Town" "Museum" 12)
  Ride("Yellow" "Museum" "Airport" 8)
  Ride("Purple" "Market" "University" 7)
  Ride("Yellow" "Old Town" "Museum" 10)
]
