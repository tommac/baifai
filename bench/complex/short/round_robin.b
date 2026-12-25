!b round_robin
rec Match home away
rec TeamRow team played won drawn lost goals_for goals_against goal_difference points

validate_teams(teams)
  need len(teams) > 1 "a tournament needs at least two teams"
  need distinct(teams) "team names must be unique"
  need all(teams it != "") "team names cannot be empty"

schedule(teams)
  validate_teams(teams)
  names = teams + [""] * (len(teams) % 2)
  n = len(names)
  for r in 0..<n - 1
    fixtures = []
    for i in 0..<n // 2
      home = names[i]
      away = names[n - 1 - i]
      if home and away: fixtures += Match(away home) if (r + i) % 2 else Match(home away)
    emit fixtures
    names = names[:1] + names[-1:] + names[1:-1]

all_pairings(rounds)
  for r fixtures in enumerate(rounds)
    for i m in fixtures: emit (r i m)

check_results(teams rounds results)
  fixtures = all_pairings(rounds)
  known = map(fixtures (.0 .1))
  need all(keys(results) it in known) "result refers to an unknown fixture"
  need all(vals(results) min(.0 .1) >= 0) "scores cannot be negative"
  need all(fixtures .2.home in teams and .2.away in teams) "fixture contains an unknown team"

matches_for(team teams results)
  for r i m in all_pairings(schedule(teams))
    if (r i) in results
      a b = results[(r i)]
      if team == m.home: emit (m.away "home" a b)
      if team == m.away: emit (m.home "away" b a)

team_row(team teams results)
  games = matches_for(team teams results)
  won = count(games .2 > .3)
  drawn = count(games .2 == .3)
  scored = sum(games .2)
  conceded = sum(games .3)
  TeamRow(team len(games) won drawn len(games) - won - drawn scored conceded scored - conceded 3 * won + drawn)

league_table(teams results)
  check_results(teams schedule(teams) results)
  sort(map(teams team_row(it teams results)) -points -goal_difference -goals_for team)

remaining_fixtures(teams results) = map(keep(all_pairings(schedule(teams)) (.0 .1) not in results) .2)
result_key_map(teams sought) = set(map(keep(all_pairings(schedule(teams)) .2 == sought) (.0 .1)))

TEAMS = ["Aster" "Birch" "Cedar" "Dune"]
RESULTS = {(0 0): (2 1) (0 1): (0 0) (1 0): (3 2) (1 1): (1 0)}
