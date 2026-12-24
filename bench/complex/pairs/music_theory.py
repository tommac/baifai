"""Integer-only note spelling, scales, chords, and rhythmic patterns."""

NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
PITCHES = {name: index for index, name in enumerate(NAMES)}
PITCHES.update({"DB": 1, "EB": 3, "GB": 6, "AB": 8, "BB": 10})
SCALES = {
    "major": (0, 2, 4, 5, 7, 9, 11),
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "pentatonic": (0, 2, 4, 7, 9),
}
CHORDS = {
    "major": (0, 4, 7),
    "minor": (0, 3, 7),
    "diminished": (0, 3, 6),
    "seventh": (0, 4, 7, 10),
}


def note_name(midi):
    """Convert a MIDI-style integer to a pitch class and octave."""
    if midi < 0 or midi > 127:
        raise ValueError("note must be in the 0 to 127 range")
    return NAMES[midi % 12] + str(midi // 12 - 1)


def parse_note(name):
    """Parse names such as C4, F#3, and Eb5 into integers."""
    if len(name) < 2:
        raise ValueError("note is missing an octave")
    octave = int(name[-1])
    pitch = name[:-1].upper()
    if pitch not in PITCHES or not -1 <= octave <= 9:
        raise ValueError("unknown note " + name)
    midi = (octave + 1) * 12 + PITCHES[pitch]
    if midi > 127:
        raise ValueError("note exceeds MIDI range")
    return midi


def transpose(note, semitones):
    """Transpose either a note name or integer, preserving the input style."""
    if isinstance(note, str):
        return note_name(parse_note(note) + semitones)
    return note_name(note + semitones)


def scale(root, kind="major", octaves=1):
    """Build a scale from pitch-class intervals and a named root."""
    if kind not in SCALES:
        raise KeyError("unknown scale " + kind)
    if octaves < 1:
        raise ValueError("at least one octave is required")
    start = parse_note(root)
    intervals = SCALES[kind]
    notes = [start + interval for interval in intervals]
    for octave in range(1, octaves):
        notes.extend(start + octave * 12 + interval for interval in intervals)
    notes.append(start + octaves * 12)
    return tuple(note_name(note) for note in notes)


def chord(root, kind="major", inversion=0):
    """Return chord tones, rotating the bass upward for inversions."""
    if kind not in CHORDS:
        raise KeyError("unknown chord " + kind)
    start = parse_note(root)
    notes = [start + interval for interval in CHORDS[kind]]
    for _ in range(inversion % len(notes)):
        notes.append(notes.pop(0) + 12)
    return tuple(note_name(note) for note in notes)


def scale_degree(root, kind, degree):
    """Select a one-based scale degree, allowing degrees beyond one octave."""
    intervals = SCALES[kind]
    if degree < 1:
        raise ValueError("scale degrees start at one")
    start = parse_note(root)
    octave, index = divmod(degree - 1, len(intervals))
    return note_name(start + octave * 12 + intervals[index])


def triad_quality(root, kind, degree):
    """Classify diatonic triads as major, minor, or diminished."""
    intervals = SCALES[kind]
    start = parse_note(root)
    octave, index = divmod(degree - 1, len(intervals))
    base = start + octave * 12 + intervals[index]
    second = start + (octave + (index + 2) // len(intervals)) * 12
    second += intervals[(index + 2) % len(intervals)]
    third = start + (octave + (index + 4) // len(intervals)) * 12
    third += intervals[(index + 4) % len(intervals)]
    first_interval = second - base
    second_interval = third - second
    if (first_interval, second_interval) == (4, 3):
        return "major"
    if (first_interval, second_interval) == (3, 4):
        return "minor"
    if (first_interval, second_interval) == (3, 3):
        return "diminished"
    return "other"


def harmonize(root, kind="major"):
    """Return the seven diatonic triads with their scale-degree numbers."""
    return tuple(
        (degree, scale_degree(root, kind, degree), triad_quality(root, kind, degree))
        for degree in range(1, len(SCALES[kind]) + 1)
    )


def euclidean_rhythm(pulses, steps):
    """Distribute pulses evenly with integer bucket arithmetic."""
    if not 0 <= pulses <= steps or steps < 1:
        raise ValueError("require zero to steps pulses and positive steps")
    pattern = []
    previous = 0
    for index in range(steps):
        current = ((index + 1) * pulses) // steps
        pattern.append("x" if current != previous else "-")
        previous = current
    return "".join(pattern)


def rotate_rhythm(pattern, amount):
    """Rotate a rhythm while preserving its length and pulse count."""
    if not pattern or any(char not in "x-" for char in pattern):
        raise ValueError("rhythm must contain only x and -")
    offset = amount % len(pattern)
    return pattern[offset:] + pattern[:offset]


def rhythm_positions(pattern):
    """Return zero-based pulse positions in a rhythm string."""
    return tuple(index for index, char in enumerate(pattern) if char == "x")


def interval_between(lower, upper):
    """Describe simple intervals by semitone distance and short name."""
    distance = parse_note(upper) - parse_note(lower)
    names = {
        0: "unison", 1: "minor second", 2: "major second",
        3: "minor third", 4: "major third", 5: "perfect fourth",
        6: "tritone", 7: "perfect fifth", 8: "minor sixth",
        9: "major sixth", 10: "minor seventh", 11: "major seventh",
        12: "octave",
    }
    return distance, names.get(distance, "compound or descending")

# >>> note_name(60)
# >>> parse_note("F#3")
# >>> transpose("C4", 7)
# >>> scale("D4", "minor")
# >>> chord("C4", "seventh", 2)
# >>> harmonize("C4")
# >>> euclidean_rhythm(5, 12)
# >>> interval_between("C4", "G4")
