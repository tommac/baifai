"""Calls that count.py and check.py make besides the documented ones: every function is reached, and some calls have to fail."""

MORE = {
    "life_grid": ["blank_grid(3, 2)", "normalize(GLIDER)", 'place(blank_grid(4, 4), [".#", "##"], 1, 2)', "detect_period(GLIDER, 3)",
                  "normalize(blank_grid(2, 2))", 'make_grid(["##", "#"])', 'make_grid(["#x"])'],
    "warehouse_inventory": ["packs_needed(7, 3)", "packs_needed(1, 0)", 'receive_stock(STOCK, {"Z": 1})', 'allocate_order(STOCK, [OrderLine("A10", 0)])'],
    "knight_tour": ["is_closed_tour(find_tour(5, (0, 0)))", "render_board(tour_board(find_tour(5, (0, 0)), 5))", "find_tour(3, (0, 0))",
                    "find_tour(5, (5, 0))", 'parse_square("a0")', 'parse_square("d")', "knight_distance(3, (0, 0), (1, 1))", "verify_tour([(0, 0), (1, 2)], 5)"],
    "transit_router": ['shortest_journey(NETWORK, "Airport", "Harbor")', 'describe_journey(shortest_journey(NETWORK, "Airport", "Harbor"))', "stops(NETWORK)",
                       'line_changes(shortest_journey(NETWORK, "Airport", "Harbor"))', 'reachable_stops(NETWORK, "Harbor", -1)', 'stops([Ride("X", "A", "B", 0)])',
                       'shortest_journey([Ride("X", "A", "B", 0)], "A", "B")', 'fewest_rides(NETWORK, "Harbor", "Airport")'],
    "boolean_logic": ['parse("A & (B")', 'parse("A B")', 'parse("A $ B")', 'parse("")', 'parse("A <-> B <-> !!C -> 0")', 'evaluate(parse("A"), {"B": True})', 'simplify(parse("!!A <-> A"))',
                      'simplify(parse("(1 -> A) | !(B -> 0)"))', 'equivalent(parse("A & B"), parse("B & A & (C | !C)"))', 'is_tautology(parse("A | B"))', 'render(simplify(parse("A & 0 -> B")))'],
    "classical_ciphers": ['key_shifts("LEMON")', 'key_shifts("1")', 'rail_fence_encrypt("ABC", 1)', 'rail_fence_encrypt("ABC", 5)', 'frequency_distance("")', 'normalize("a  b, c", True)', "rail_pattern(9, 3)"],
    "deterministic_maze": ["make_maze(4, 7)", "make_maze(6, 7)", "crop_maze(make_maze(9, 7), 3, 0, 2, 5)", "make_maze(15, 21)", "entrances(make_maze(9, 7))"],
    "music_theory": ["rotate_rhythm(euclidean_rhythm(3, 8), 2)", 'rotate_rhythm("xo", 1)', 'rhythm_positions("x--x-")', 'parse_note("H3")', 'parse_note("Bb3")', "note_name(128)", 'scale("C4", "blues")',
                     'scale("C4", "pentatonic", 2)', 'scale_degree("C4", "major", 9)', 'triad_quality("C4", "dorian", 2)', 'interval_between("G4", "C4")', "euclidean_rhythm(9, 8)", 'chord("A3", "minor", 4)'],
    "round_robin": ['result_key_map(TEAMS, Match("Birch", "Cedar"))', 'schedule(("A", "A"))', "all_pairings(schedule(TEAMS))[0]", 'league_table(TEAMS, {(9, 9): (1, 1)})',
                    'league_table(TEAMS, {(0, 0): (-1, 1)})', 'matches_for("Dune", TEAMS, RESULTS)', 'check_results(TEAMS, schedule(("A", "B")), {(0, 0): (1, 1)})'],
}
