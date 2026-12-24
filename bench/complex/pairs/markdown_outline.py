"""Analyze Markdown-like documents without reading or writing any files."""

from dataclasses import dataclass, field
import re

HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
LINK = re.compile(r"\[([^]]+)]\(([^)]+)\)")
WORD = re.compile(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*")


@dataclass
class Section:
    title: str
    level: int
    lines: list = field(default_factory=list)
    children: list = field(default_factory=list)


def parse_document(text):
    """Build a hierarchy of sections from ATX-style Markdown headings."""
    root = Section("", 0)
    stack = [root]
    for raw_line in text.splitlines():
        match = HEADING.match(raw_line)
        if match:
            level = len(match.group(1))
            section = Section(match.group(2), level)
            while stack[-1].level >= level:
                stack.pop()
            stack[-1].children.append(section)
            stack.append(section)
        else:
            stack[-1].lines.append(raw_line)
    return tuple(root.children)


def walk_sections(sections):
    """Yield sections in document order, including nested descendants."""
    for section in sections:
        yield section
        yield from walk_sections(section.children)


def slugify(title):
    """Make a simple lowercase anchor from a section title."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug or "section"


def unique_slugs(sections):
    """Generate unique anchors using numeric suffixes for duplicate titles."""
    used = {}
    output = []
    for section in walk_sections(sections):
        base = slugify(section.title)
        used[base] = used.get(base, 0) + 1
        suffix = "" if used[base] == 1 else "-" + str(used[base])
        output.append(base + suffix)
    return tuple(output)


def table_of_contents(sections):
    """Return an indented Markdown list linking to every section."""
    lines = []
    slugs = iter(unique_slugs(sections))

    def render(nodes):
        for node in nodes:
            indent = "  " * (node.level - 1)
            lines.append(indent + "- [" + node.title + "](#" + next(slugs) + ")")
            render(node.children)

    render(sections)
    return "\n".join(lines)


def section_text(section):
    """Include a section's own body and all nested section bodies."""
    parts = [section.title] + section.lines
    for child in section.children:
        parts.append(section_text(child))
    return "\n".join(parts)


def word_counts(sections):
    """Count words per section including content in nested sections."""
    return tuple(
        (section.title, len(WORD.findall(section_text(section))))
        for section in walk_sections(sections)
    )


def reading_minutes(text, words_per_minute=250):
    """Round reading time up to a whole minute, with a one-minute minimum."""
    if words_per_minute < 1:
        raise ValueError("reading speed must be positive")
    words = len(WORD.findall(text))
    if words == 0:
        return 0
    return (words + words_per_minute - 1) // words_per_minute


def extract_links(text):
    """Return inline link labels and targets in source order."""
    return tuple((match.group(1), match.group(2)) for match in LINK.finditer(text))


def find_section(sections, title):
    """Find a section by case-insensitive exact title."""
    sought = title.casefold()
    for section in walk_sections(sections):
        if section.title.casefold() == sought:
            return section
    return None


def strip_markup(text):
    """Remove basic emphasis, code ticks, and link syntax for plain reading."""
    text = LINK.sub(lambda match: match.group(1), text)
    text = re.sub(r"[*_`]+", "", text)
    return "\n".join(
        HEADING.sub(lambda match: match.group(2), line)
        for line in text.splitlines()
    )


def heading_levels(sections):
    """Summarize how many headings occur at each level."""
    counts = {level: 0 for level in range(1, 7)}
    for section in walk_sections(sections):
        counts[section.level] += 1
    return tuple((level, count) for level, count in counts.items() if count)


def outline_titles(sections):
    """Return only the hierarchy and titles, omitting all body text."""
    return tuple(
        (section.level, section.title, outline_titles(section.children))
        for section in sections
    )


SAMPLE = """# Field Guide
An [overview](https://example.com/guide) of *coastal habitats*.

## Shoreline
Tides shape the upper beach and lower beach.

### Rock Pools
Small pools shelter crabs, snails, and anemones.

### Sand Flats
Birds probe the sand for worms.

## Salt Marsh
Grasses tolerate salt and regular flooding.

## Shoreline
Repeated headings demonstrate stable anchor generation.
"""

# >>> parse_document(SAMPLE)
# >>> unique_slugs(parse_document(SAMPLE))
# >>> table_of_contents(parse_document(SAMPLE))
# >>> word_counts(parse_document(SAMPLE))
# >>> reading_minutes(SAMPLE, 20)
# >>> extract_links(SAMPLE)
# >>> outline_titles(parse_document(SAMPLE))
# >>> heading_levels(parse_document(SAMPLE))
