"""Round-robin scheduling, results, rankings, and remaining fixtures."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Match:
    home: str
    away: str


@dataclass(frozen=True)
class TeamRow:
    team: str
    played: int
    won: int
    drawn: int
    lost: int
    goals_for: int
    goals_against: int
    goal_difference: int
    points: int


def validate_teams(teams):
    """Require at least two distinct nonempty team names."""
    names = tuple(teams)
    if len(names) < 2:
        raise ValueError("a tournament needs at least two teams")
    if len(set(names)) != len(names):
        raise ValueError("team names must be unique")
    if any(not name for name in names):
        raise ValueError("team names cannot be empty")
    return names


def schedule(teams):
    """Use the circle method to produce rounds with no repeated pairing."""
    names = list(validate_teams(teams))
    if len(names) % 2:
        names.append(None)
    count = len(names)
    rounds = []
    for round_index in range(count - 1):
        fixtures = []
        for index in range(count // 2):
            home = names[index]
            away = names[count - 1 - index]
            if home is not None and away is not None:
                if (round_index + index) % 2:
                    home, away = away, home
                fixtures.append(Match(home, away))
        rounds.append(tuple(fixtures))
        names = [names[0]] + [names[-1]] + names[1:-1]
    return tuple(rounds)


def all_pairings(rounds):
    """Flatten rounds while retaining round and match positions."""
    return tuple(
        (round_index, match_index, match)
        for round_index, fixtures in enumerate(rounds)
        for match_index, match in enumerate(fixtures)
    )


def check_results(teams, rounds, results):
    """Validate score keys and ensure every scheduled score is nonnegative."""
    valid_keys = {
        (round_index, match_index)
        for round_index, match_index, _ in all_pairings(rounds)
    }
    if any(key not in valid_keys for key in results):
        raise KeyError("result refers to an unknown fixture")
    for home_score, away_score in results.values():
        if home_score < 0 or away_score < 0:
            raise ValueError("scores cannot be negative")
    known = set(teams)
    for _, _, match in all_pairings(rounds):
        if match.home not in known or match.away not in known:
            raise ValueError("fixture contains an unknown team")


def blank_row(team):
    """Create mutable counters for one team."""
    return {
        "team": team,
        "played": 0,
        "won": 0,
        "drawn": 0,
        "lost": 0,
        "goals_for": 0,
        "goals_against": 0,
        "points": 0,
    }


def apply_result(table, match, score):
    """Apply one match score to two mutable team records."""
    home_score, away_score = score
    home = table[match.home]
    away = table[match.away]
    for row, scored, conceded in (
        (home, home_score, away_score),
        (away, away_score, home_score),
    ):
        row["played"] += 1
        row["goals_for"] += scored
        row["goals_against"] += conceded
    if home_score > away_score:
        home["won"] += 1
        home["points"] += 3
        away["lost"] += 1
    elif away_score > home_score:
        away["won"] += 1
        away["points"] += 3
        home["lost"] += 1
    else:
        home["drawn"] += 1
        away["drawn"] += 1
        home["points"] += 1
        away["points"] += 1


def league_table(teams, results):
    """Calculate standings ordered by points, goal difference, and name."""
    names = validate_teams(teams)
    rounds = schedule(names)
    check_results(names, rounds, results)
    table = {team: blank_row(team) for team in names}
    for round_index, match_index, match in all_pairings(rounds):
        key = (round_index, match_index)
        if key in results:
            apply_result(table, match, results[key])
    rows = []
    for row in table.values():
        rows.append(TeamRow(
            team=row["team"],
            played=row["played"],
            won=row["won"],
            drawn=row["drawn"],
            lost=row["lost"],
            goals_for=row["goals_for"],
            goals_against=row["goals_against"],
            goal_difference=row["goals_for"] - row["goals_against"],
            points=row["points"],
        ))
    return tuple(sorted(
        rows,
        key=lambda row: (-row.points, -row.goal_difference, -row.goals_for, row.team),
    ))


def remaining_fixtures(teams, results):
    """Return unplayed fixtures in their original scheduled order."""
    rounds = schedule(teams)
    return tuple(
        match for round_index, match_index, match in all_pairings(rounds)
        if (round_index, match_index) not in results
    )


def matches_for(team, teams, results):
    """List a team's played fixtures with venue and score."""
    output = []
    for round_index, match_index, match in all_pairings(schedule(teams)):
        if team not in (match.home, match.away):
            continue
        key = (round_index, match_index)
        if key not in results:
            continue
        home_score, away_score = results[key]
        if team == match.home:
            output.append((match.away, "home", home_score, away_score))
        else:
            output.append((match.home, "away", away_score, home_score))
    return tuple(output)


def result_key_map(teams, sought):
    """Locate all scheduled positions of a particular match object."""
    return {
        (round_index, match_index)
        for round_index, match_index, match in all_pairings(schedule(teams))
        if match == sought
    }


TEAMS = ("Aster", "Birch", "Cedar", "Dune")
RESULTS = {
    (0, 0): (2, 1),
    (0, 1): (0, 0),
    (1, 0): (3, 2),
    (1, 1): (1, 0),
}

# >>> schedule(TEAMS)
# >>> all_pairings(schedule(TEAMS))
# >>> league_table(TEAMS, RESULTS)
# >>> remaining_fixtures(TEAMS, RESULTS)
# >>> matches_for("Aster", TEAMS, RESULTS)
# >>> schedule(("North", "South", "West"))
