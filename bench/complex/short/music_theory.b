!b music_theory
NAMES = words("C C# D D# E F F# G G# A A# B C DB D EB E F GB G AB A BB B")
SCALES = {"major": [0 2 4 5 7 9 11] "minor": [0 2 3 5 7 8 10] "dorian": [0 2 3 5 7 9 10] "pentatonic": [0 2 4 7 9]}
CHORDS = {"major": [0 4 7] "minor": [0 3 7] "diminished": [0 3 6] "seventh": [0 4 7 10]}
INTERVALS = split("unison,minor second,major second,minor third,major third,perfect fourth,tritone,perfect fifth,minor sixth,major sixth,minor seventh,major seventh,octave" ",")

note_name(midi)
  need 0 <= midi < 128 "note must be in the 0 to 127 range"
  NAMES[midi % 12] + str(midi // 12 - 1)

parse_note(name)
  need len(name) > 1 "note is missing an octave"
  pitch = upper(name[:-1])
  need pitch in NAMES "unknown note {name}"
  midi = 12 * int(name[-1]) + 12 + find(NAMES pitch) % 12
  need midi < 128 "note exceeds MIDI range"
  midi

transpose(note semitones) = note_name(parse_note(note) + semitones)

scale(root kind="major" octaves=1)
  need kind in SCALES "unknown scale {kind}"
  need octaves > 0 "at least one octave is required"
  start = parse_note(root)
  map(flat(map(0..<octaves o: map(SCALES[kind] 12 * o + it))) + [12 * octaves] note_name(start + it))

chord(root kind="major" inversion=0)
  need kind in CHORDS "unknown chord {kind}"
  start = parse_note(root)
  notes = CHORDS[kind]
  do inversion % len(notes): notes = notes[1:] + [notes[0] + 12]
  map(notes note_name(start + it))

degree_note(root kind i)
  s = SCALES[kind]
  parse_note(root) + 12 * (i // len(s)) + s[i % len(s)]

scale_degree(root kind degree)
  need degree > 0 "scale degrees start at one"
  note_name(degree_note(root kind degree - 1))

triad_quality(root kind degree)
  a = degree_note(root kind degree - 1)
  b = degree_note(root kind degree + 1)
  c = degree_note(root kind degree + 3)
  {(4 3): "major" (3 4): "minor" (3 3): "diminished"}.get((b - a c - b) "other")

harmonize(root kind="major") = map(1..len(SCALES[kind]) (it scale_degree(root kind it) triad_quality(root kind it)))

euclidean_rhythm(pulses steps)
  need 0 <= pulses <= steps and steps > 0 "require zero to steps pulses and positive steps"
  join(map(1..steps "x" if it * pulses // steps > (it - 1) * pulses // steps else "-"))

rotate_rhythm(pattern amount)
  need pattern and all(pattern it in "x-") "rhythm must contain only x and -"
  k = amount % len(pattern)
  pattern[k:] + pattern[:k]

rhythm_positions(pattern) = keep(0..<len(pattern) pattern[it] == "x")

interval_between(lower upper)
  d = parse_note(upper) - parse_note(lower)
  (d INTERVALS[d] if 0 <= d <= 12 else "compound or descending")
