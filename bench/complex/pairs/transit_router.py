"""Plan deterministic journeys on a small directed transit network."""

from collections import deque
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count


@dataclass(frozen=True)
class Ride:
    line: str
    origin: str
    destination: str
    minutes: int


@dataclass(frozen=True)
class Journey:
    origin: str
    destination: str
    minutes: int
    rides: tuple


def validate_network(rides):
    """Check travel times and reject obviously malformed services."""
    rides = tuple(rides)
    for ride in rides:
        if ride.minutes < 1:
            raise ValueError("every ride must take at least one minute")
        if ride.origin == ride.destination:
            raise ValueError("a ride must connect different stops")
        if not ride.line or not ride.origin or not ride.destination:
            raise ValueError("line and stop names cannot be empty")
    return rides


def departures(rides):
    """Index rides by origin while preserving their declared order."""
    index = {}
    for ride in validate_network(rides):
        index.setdefault(ride.origin, []).append(ride)
    return index


def stops(rides):
    """Return every named stop in alphabetical order."""
    return tuple(sorted({
        stop for ride in rides for stop in (ride.origin, ride.destination)
    }))


def shortest_journey(rides, origin, destination):
    """Find a minimum-minute journey with Dijkstra's algorithm."""
    index = departures(rides)
    serial = count()
    queue = [(0, next(serial), origin, ())]
    best = {origin: 0}
    while queue:
        minutes, _, stop, path = heappop(queue)
        if minutes != best.get(stop):
            continue
        if stop == destination:
            return Journey(origin, destination, minutes, path)
        for ride in index.get(stop, ()):
            arrival = minutes + ride.minutes
            if arrival < best.get(ride.destination, arrival + 1):
                best[ride.destination] = arrival
                heappush(
                    queue,
                    (arrival, next(serial), ride.destination, path + (ride,)),
                )
    return None


def fewest_rides(rides, origin, destination):
    """Find a journey with the fewest services, ignoring travel time."""
    index = departures(rides)
    queue = deque([(origin, ())])
    visited = {origin}
    while queue:
        stop, path = queue.popleft()
        if stop == destination:
            total = sum(ride.minutes for ride in path)
            return Journey(origin, destination, total, path)
        for ride in index.get(stop, ()):
            if ride.destination not in visited:
                visited.add(ride.destination)
                queue.append((ride.destination, path + (ride,)))
    return None


def reachable_stops(rides, origin, maximum_minutes):
    """Return the earliest arrival within a nonnegative travel budget."""
    if maximum_minutes < 0:
        raise ValueError("travel budget cannot be negative")
    index = departures(rides)
    best = {origin: 0}
    queue = deque([origin])
    while queue:
        stop = queue.popleft()
        for ride in index.get(stop, ()):
            arrival = best[stop] + ride.minutes
            if arrival > maximum_minutes:
                continue
            if arrival < best.get(ride.destination, arrival + 1):
                best[ride.destination] = arrival
                queue.append(ride.destination)
    return tuple(sorted(best.items(), key=lambda item: (item[1], item[0])))


def line_changes(journey):
    """Count transitions between differently named transit lines."""
    if journey is None:
        return None
    return sum(
        earlier.line != later.line
        for earlier, later in zip(journey.rides, journey.rides[1:])
    )


def journey_legs(journey):
    """Group consecutive rides on the same line into readable legs."""
    if journey is None or not journey.rides:
        return ()
    groups = []
    for ride in journey.rides:
        if groups and groups[-1][0] == ride.line:
            groups[-1][1].append(ride)
        else:
            groups.append((ride.line, [ride]))
    return tuple(
        (
            line,
            leg[0].origin,
            leg[-1].destination,
            sum(ride.minutes for ride in leg),
            len(leg),
        )
        for line, leg in groups
    )


def describe_journey(journey):
    """Format the journey and its line-grouped legs as plain text."""
    if journey is None:
        return "No journey available"
    lines = [
        journey.origin + " to " + journey.destination,
        "Total: " + str(journey.minutes) + " minutes",
    ]
    for line, origin, destination, minutes, count_rides in journey_legs(journey):
        lines.append(
            line + ": " + origin + " -> " + destination
            + " (" + str(count_rides) + " rides, " + str(minutes) + " minutes)"
        )
    return "\n".join(lines)


def direct_services(rides, origin, destination):
    """List every nonstop option, fastest first."""
    matching = [
        ride for ride in rides
        if ride.origin == origin and ride.destination == destination
    ]
    return tuple(sorted(matching, key=lambda ride: (ride.minutes, ride.line)))


NETWORK = (
    Ride("Blue", "Harbor", "Old Town", 4),
    Ride("Blue", "Old Town", "Central", 5),
    Ride("Red", "Central", "Museum", 3),
    Ride("Green", "Harbor", "Market", 6),
    Ride("Green", "Market", "Central", 4),
    Ride("Red", "Central", "University", 2),
    Ride("Red", "University", "Museum", 4),
    Ride("Yellow", "Old Town", "Museum", 12),
    Ride("Yellow", "Museum", "Airport", 8),
    Ride("Purple", "Market", "University", 7),
    Ride("Yellow", "Old Town", "Museum", 10),
)

# >>> shortest_journey(NETWORK, "Harbor", "Museum")
# >>> fewest_rides(NETWORK, "Harbor", "Museum")
# >>> reachable_stops(NETWORK, "Harbor", 10)
# >>> line_changes(shortest_journey(NETWORK, "Harbor", "Museum"))
# >>> journey_legs(shortest_journey(NETWORK, "Harbor", "Airport"))
# >>> describe_journey(shortest_journey(NETWORK, "Harbor", "Museum"))
# >>> direct_services(NETWORK, "Old Town", "Museum")
