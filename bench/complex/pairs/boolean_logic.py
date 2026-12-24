"""Parse, evaluate, and simplify Boolean expressions with truth tables."""

from itertools import product
import re

TOKEN = re.compile(
    r"\s*(?:(?P<op><->|->|[!&|()])|(?P<constant>[01])|"
    r"(?P<name>[A-Za-z][A-Za-z0-9_]*)|(?P<invalid>.\s*))"
)


def tokenize(text):
    """Split a Boolean expression into validated tokens."""
    tokens = []
    position = 0
    while position < len(text):
        match = TOKEN.match(text, position)
        if match is None or match.lastgroup == "invalid":
            raise ValueError("invalid token at position " + str(position))
        tokens.append(match.group(match.lastgroup))
        position = match.end()
    return tokens


class Parser:
    """Recursive-descent parser for equivalence, implication, and negation."""

    def __init__(self, text):
        self.tokens = tokenize(text)
        self.position = 0

    def peek(self, token=None):
        if self.position >= len(self.tokens):
            return token is None
        return self.tokens[self.position] == token if token else True

    def take(self, expected=None):
        if self.position >= len(self.tokens):
            raise ValueError("unexpected end of expression")
        token = self.tokens[self.position]
        if expected is not None and token != expected:
            raise ValueError("expected " + expected)
        self.position += 1
        return token

    def parse(self):
        tree = self.equivalence()
        if self.position != len(self.tokens):
            raise ValueError("unexpected token " + self.tokens[self.position])
        return tree

    def equivalence(self):
        tree = self.implication()
        while self.peek("<->"):
            self.take()
            tree = ("equiv", tree, self.implication())
        return tree

    def implication(self):
        tree = self.disjunction()
        if self.peek("->"):
            self.take()
            return ("implies", tree, self.implication())
        return tree

    def disjunction(self):
        tree = self.conjunction()
        while self.peek("|"):
            self.take()
            tree = ("or", tree, self.conjunction())
        return tree

    def conjunction(self):
        tree = self.negation()
        while self.peek("&"):
            self.take()
            tree = ("and", tree, self.negation())
        return tree

    def negation(self):
        if self.peek("!"):
            self.take()
            return ("not", self.negation())
        return self.atom()

    def atom(self):
        if self.peek("("):
            self.take("(")
            tree = self.equivalence()
            self.take(")")
            return tree
        token = self.take()
        if token in ("0", "1"):
            return ("constant", token == "1")
        if token in {"&", "|", "->", "<->", "!"}:
            raise ValueError("expected a variable")
        return ("variable", token)


def parse(text):
    """Parse expression text into a compact tuple tree."""
    return Parser(text).parse()


def variables(tree):
    """Return variable names in alphabetical order."""
    found = set()

    def visit(node):
        if node[0] == "variable":
            found.add(node[1])
        elif node[0] == "not":
            visit(node[1])
        elif node[0] != "constant":
            visit(node[1])
            visit(node[2])

    visit(tree)
    return tuple(sorted(found))


def evaluate(tree, environment):
    """Evaluate a parsed expression using a variable-to-Boolean mapping."""
    kind = tree[0]
    if kind == "constant":
        return tree[1]
    if kind == "variable":
        if tree[1] not in environment:
            raise KeyError("missing variable " + tree[1])
        return bool(environment[tree[1]])
    if kind == "not":
        return not evaluate(tree[1], environment)
    left = evaluate(tree[1], environment)
    right = evaluate(tree[2], environment)
    if kind == "and":
        return left and right
    if kind == "or":
        return left or right
    if kind == "implies":
        return not left or right
    if kind == "equiv":
        return left == right
    raise ValueError("unknown expression node")


def truth_table(tree):
    """Return assignments and results for every Boolean input combination."""
    names = variables(tree)
    rows = []
    for values in product((False, True), repeat=len(names)):
        environment = dict(zip(names, values))
        rows.append((tuple(zip(names, values)), evaluate(tree, environment)))
    return tuple(rows)


def is_tautology(tree):
    """Check whether every row of the truth table is true."""
    return all(result for _, result in truth_table(tree))


def equivalent(first, second):
    """Check semantic equality across both expressions' shared variables."""
    names = tuple(sorted(set(variables(first)) | set(variables(second))))
    for values in product((False, True), repeat=len(names)):
        environment = dict(zip(names, values))
        if evaluate(first, environment) != evaluate(second, environment):
            return False
    return True


def simplify(tree):
    """Apply safe local identities without changing expression meaning."""
    kind = tree[0]
    if kind in ("constant", "variable"):
        return tree
    if kind == "not":
        child = simplify(tree[1])
        if child[0] == "constant":
            return "constant", not child[1]
        if child[0] == "not":
            return simplify(child[1])
        return "not", child
    left = simplify(tree[1])
    right = simplify(tree[2])
    if kind == "and":
        if left == ("constant", False) or right == ("constant", False):
            return "constant", False
        if left == ("constant", True):
            return right
        if right == ("constant", True):
            return left
        if left == right:
            return left
    if kind == "or":
        if left == ("constant", True) or right == ("constant", True):
            return "constant", True
        if left == ("constant", False):
            return right
        if right == ("constant", False):
            return left
        if left == right:
            return left
    if kind == "implies":
        if left == ("constant", False) or right == ("constant", True):
            return "constant", True
        if left == ("constant", True):
            return right
        if right == ("constant", False):
            return simplify(("not", left))
        if left == right:
            return "constant", True
    if kind == "equiv" and left == right:
        return "constant", True
    return kind, left, right


def render(tree):
    """Render an expression with explicit parentheses around binary nodes."""
    kind = tree[0]
    if kind == "constant":
        return "1" if tree[1] else "0"
    if kind == "variable":
        return tree[1]
    if kind == "not":
        return "!" + render(tree[1])
    symbols = {"and": "&", "or": "|", "implies": "->", "equiv": "<->"}
    return "(" + render(tree[1]) + " " + symbols[kind] + " " + render(tree[2]) + ")"


# >>> parse("A & !B -> C")
# >>> variables(parse("(ready & enabled) -> running"))
# >>> evaluate(parse("A | !B"), {"A": False, "B": False})
# >>> truth_table(parse("A -> B"))
# >>> is_tautology(parse("A -> (B -> A)"))
# >>> equivalent(parse("A -> B"), parse("!A | B"))
# >>> simplify(parse("A & 1 | A"))
# >>> render(parse("A & !B -> C"))
