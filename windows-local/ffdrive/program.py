"""Small programs that the model writes and that run here. They are its reflexes: it looks once, understands what is going on, and writes down how to go on. The PC does
that sixty times a second, without asking again.

What stands on a screen can try to talk the model into something, so a program can do no more than what it is given: to look at the window in front, and to click and
type there. Only the plain parts of Python get through: no imports, no classes, no names with an underline in front, and of every object only the parts in PARTS. So
there is no way to a file, the network or another program. Every loop looks whether the user wants it to end.
"""

from __future__ import annotations

import ast
import builtins
import collections
import heapq
import itertools
import math
import random
import re
import time
import types

LONGEST = 12000  # letters of a program
MOST = 5_000_000  # steps of one range, and entries of a list that is made at once
NODES = tuple(
    getattr(ast, name)
    for name in (
        "Module Expr Assign AugAssign AnnAssign For While If Break Continue Pass FunctionDef Return Lambda arguments arg Call keyword Name Load Store Del Delete Constant BinOp UnaryOp BoolOp Compare "
        "IfExp List Tuple Dict Set ListComp SetComp DictComp GeneratorExp comprehension Subscript Slice Starred Attribute JoinedStr FormattedValue Nonlocal Global Try ExceptHandler NamedExpr Assert Raise "
        "operator unaryop boolop cmpop"
    ).split()
)
PLAIN = (
    "abs all any bool dict divmod enumerate filter float frozenset int isinstance iter len list map max min next reversed round set slice sorted str sum tuple zip chr ord hash repr bin hex True False None "
    "Exception ValueError IndexError KeyError TypeError ZeroDivisionError StopIteration AttributeError RuntimeError ArithmeticError LookupError"
).split()
# Modules as far as a program may need them. They are there without an import.
MODULES = dict(
    math=(
        math,
        "sqrt hypot sin cos tan asin acos atan atan2 pi tau e floor ceil inf nan log log2 log10 exp degrees radians dist comb perm factorial gcd lcm prod isqrt trunc copysign fabs isclose isinf isnan",
    ),
    random=(random, "random randint choice shuffle uniform sample randrange seed choices gauss"),
    itertools=(
        itertools,
        "product permutations combinations combinations_with_replacement chain islice accumulate groupby pairwise zip_longest starmap takewhile dropwhile batched",
    ),
    collections=(collections, "deque Counter defaultdict OrderedDict"),
    heapq=(heapq, "heappush heappop heapify heappushpop heapreplace nlargest nsmallest"),
    re=(re, "findall search match fullmatch sub split finditer escape I IGNORECASE"),
)
PARTS = set(
    (
        "append extend insert remove pop index count sort reverse clear copy get keys values items setdefault update popitem add discard union intersection difference issubset issuperset isdisjoint "
        "symmetric_difference lower upper strip lstrip rstrip split rsplit splitlines join replace startswith endswith find rfind isdigit isdecimal isnumeric isalpha isalnum isspace isupper islower title "
        "capitalize casefold swapcase zfill ljust rjust center partition rpartition removeprefix removesuffix appendleft popleft extendleft rotate most_common elements total move_to_end "
        "fromkeys group groups start end span bit_length real imag is_integer from_iterable"
    ).split()
)
# What a program may ask of the things it is given: places on the screen, colours, the clock.
PARTS |= set(
    "x y w h width height left top right bottom color text size t box middle center r g b name time sleep monotonic perf_counter".split()
)
for _, _names in MODULES.values():
    PARTS |= set(_names.split())


class Wrong(Exception):
    """This program cannot run as it is written."""


class Halt(BaseException):
    """The program is over: it said so itself, its time is up, or the user wants something. No `except` in it holds that back."""


def _fail(node, why):
    raise Wrong(f"line {getattr(node, 'lineno', 1)}: {why}")


class _Clean(ast.NodeTransformer):
    """Lets the plain parts through and puts a look at the clock into every loop."""

    def __init__(self, given):
        self.given = given  # the names of the senses and hands
        self.own = set()  # functions of the program with such a name
        self.kept = set()  # variables of the program with such a name: spots = spots(box)

    def begin(self, tree):
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                self.own.add(node.name)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Name)
                and isinstance(node.ctx, ast.Store)
                and node.id in self.given
                or isinstance(node, ast.arg)
                and node.arg in self.given
            ):
                self.kept.add(node.id if isinstance(node, ast.Name) else node.arg)
        self.kept -= self.own
        return self.visit(tree)

    def generic_visit(self, node):
        if not isinstance(node, NODES):
            _fail(node, f"{type(node).__name__} is not possible in such a program")
        return super().generic_visit(node)

    def tick(self, node):
        return ast.copy_location(ast.Call(ast.Name("_tick", ast.Load()), [], []), node)

    def body(self, node, lines):
        return [ast.copy_location(ast.Expr(self.tick(node)), node), *lines]

    def named(self, node, name):
        if name.startswith("_") and set(name) != {"_"}:
            _fail(node, f"the name {name} is not possible, take one without _ in front")
        return name + "_" if name in self.kept else name

    def visit_Name(self, node):
        node.id = self.named(node, node.id)
        return node

    def visit_arg(self, node):
        node.arg, node.annotation = self.named(node, node.arg), None
        return node

    def visit_Global(self, node):
        node.names = [self.named(node, name) for name in node.names]
        return node

    visit_Nonlocal = visit_Global

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id in self.own:
            for one in node.keywords:  # a function of the program, and its own names for what it takes
                one.arg = one.arg and self.named(node, one.arg)
        if (
            isinstance(node.func, ast.Name) and node.func.id in self.kept
        ):  # they mean the sense, not their variable of the same name
            func = ast.copy_location(ast.Name(node.func.id, ast.Load()), node.func)
            node.args, node.keywords = (
                [self.visit(one) for one in node.args],
                [self.visit(one) for one in node.keywords],
            )
            node.func = func
            return node
        return self.generic_visit(node)

    def visit_keyword(self, node):
        if not node.arg or node.arg.startswith("_"):
            if node.arg:
                _fail(node.value, f"{node.arg} is not possible")
        node.value = self.visit(node.value)
        return node

    def visit_Attribute(self, node):
        if node.attr not in PARTS:
            _fail(node, f".{node.attr} is not there" + (", take an f-string" if node.attr.startswith("format") else ""))
        return self.generic_visit(node)

    def visit_FunctionDef(self, node):
        if node.decorator_list:
            _fail(node, "decorators are not possible")
        self.named(node, node.name)
        node.returns = None
        self.generic_visit(node)
        node.body = self.body(node, node.body)
        return node

    def visit_Lambda(self, node):
        self.generic_visit(node)
        node.body = ast.copy_location(ast.BoolOp(ast.And(), [self.tick(node), node.body]), node)
        return node

    def visit_For(self, node):
        self.generic_visit(node)
        node.body = self.body(node, node.body)
        return node

    visit_While = visit_For

    def visit_comprehension(self, node):
        self.generic_visit(node)
        node.ifs.insert(0, self.tick(node.target))
        return node

    def visit_ExceptHandler(self, node):
        if node.type is None:
            node.type = ast.copy_location(ast.Name("Exception", ast.Load()), node)
        if node.name:
            node.name = self.named(node, node.name)
        return self.generic_visit(node)

    def visit_BinOp(self, node):
        self.generic_visit(node)
        huge = (
            {ast.Pow: "_power", ast.LShift: "_shift"}.get(type(node.op))
            or isinstance(node.op, ast.Mult)
            and any(
                isinstance(side, (ast.List, ast.Tuple, ast.ListComp, ast.JoinedStr))
                or isinstance(side, ast.Constant)
                and isinstance(side.value, (str, bytes))
                for side in (node.left, node.right)
            )
            and "_times"
        )
        return (
            ast.copy_location(ast.Call(ast.Name(huge, ast.Load()), [node.left, node.right], []), node) if huge else node
        )

    def visit_AugAssign(self, node):
        if isinstance(node.op, (ast.Pow, ast.LShift)):
            _fail(node, "write that as x = x ** y")
        return self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if node.value is None:
            return ast.copy_location(ast.Pass(), node)
        return self.visit(ast.copy_location(ast.Assign([node.target], node.value), node))

    def visit_Import(self, node):
        """What is there anyway may be imported all the same: that is what one is used to write."""
        out = []
        for one in node.names:
            if one.name not in MODULES and one.name != "time":
                _fail(node, f"{one.name} is not there. Use the functions that see and act here")
            if one.asname:
                out.append(
                    ast.copy_location(
                        ast.Assign(
                            [ast.Name(self.named(node, one.asname), ast.Store())], ast.Name(one.name, ast.Load())
                        ),
                        node,
                    )
                )
        return out or ast.copy_location(ast.Pass(), node)

    def visit_ImportFrom(self, node):
        if node.module not in MODULES and node.module != "time" or node.level:
            _fail(node, f"{node.module} is not there. Use the functions that see and act here")
        out = []
        for one in node.names:
            if one.name not in PARTS or one.name == "*":
                _fail(node, f"{node.module}.{one.name} is not there")
            if (name := one.asname or one.name) not in self.given:
                out.append(
                    ast.copy_location(
                        ast.Assign(
                            [ast.Name(self.named(node, name), ast.Store())],
                            ast.Attribute(ast.Name(node.module, ast.Load()), one.name, ast.Load()),
                        ),
                        node,
                    )
                )
        return out or ast.copy_location(ast.Pass(), node)


def _range(*sizes):
    made = range(*sizes)
    if len(made) > MOST:
        raise ValueError("so many steps are not possible")
    return made


def _count(first=0, step=1):
    return itertools.islice(itertools.count(first, step), MOST)


def _power(a, b):
    if isinstance(a, int) and isinstance(b, int) and (abs(b) > 4000 or a.bit_length() * abs(b) > 200000):
        raise ValueError("this number is too large")
    return a**b


def _shift(a, b):
    if isinstance(b, int) and b > 4000:
        raise ValueError("this number is too large")
    return a << b


def _times(a, b):
    many, some = (b, a) if isinstance(b, int) else (a, b)
    if isinstance(many, int) and hasattr(some, "__len__") and many * len(some) > MOST:
        raise ValueError("so many are not possible")
    return a * b


class Program:
    """One program of the model, ready to run."""

    def __init__(self, code, given):
        """`given`: {name: function} of the senses and hands."""
        code = tidy(code)
        if len(code) > LONGEST:
            raise Wrong("this program is too long")
        self.lines = code.splitlines()
        try:
            tree = ast.parse(code, "<fast>")
        except (SyntaxError, ValueError, RecursionError) as problem:
            raise Wrong(
                f"line {getattr(problem, 'lineno', None) or 1}: {getattr(problem, 'msg', None) or problem}"
            ) from None
        if not any(not isinstance(node, (ast.Import, ast.ImportFrom)) for node in tree.body):
            raise Wrong("line 1: there is nothing to do in it")
        try:
            self.code = compile(ast.fix_missing_locations(_Clean(set(given)).begin(tree)), "<fast>", "exec")
        except (SyntaxError, ValueError) as problem:
            raise Wrong(
                f"line {getattr(problem, 'lineno', None) or 1}: {getattr(problem, 'msg', None) or problem}"
            ) from None
        self.given = given

    def run(self, alive):
        """Runs it to its end. `alive()` is called all the time, and raises Halt when it is over. What goes wrong in it comes out as Wrong, with the line."""
        steps = 0

        def tick():
            nonlocal steps
            steps += 1
            if not steps & 63:
                alive()
            return True

        plain = {name: getattr(builtins, name) for name in PLAIN if hasattr(builtins, name)}
        there = {
            name: types.SimpleNamespace(
                **{part: getattr(module, part) for part in parts.split() if hasattr(module, part)}
            )
            for name, (module, parts) in MODULES.items()
        }
        there["itertools"].count = _count
        names = {
            **there,
            **self.given,
            "__builtins__": {**plain, "range": _range},
            "_tick": tick,
            "_power": _power,
            "_shift": _shift,
            "_times": _times,
        }
        try:
            exec(self.code, names)
        except RecursionError:
            raise Wrong("a function of it calls itself without an end") from None
        except Exception as problem:
            raise Wrong(self.place(problem)) from None

    def place(self, problem):
        """Where it broke off, and why, in words that help to put it right."""
        line, trace = 0, problem.__traceback__
        while trace:
            if trace.tb_frame.f_code.co_filename == "<fast>":
                line = trace.tb_lineno
            trace = trace.tb_next
        said = str(problem) or type(problem).__name__
        if isinstance(problem, NameError):
            said = re.sub(r"\. Did you mean.*", "", said)
        elif isinstance(problem, KeyError):
            said = f"{said} is not in it"
        text = self.lines[line - 1].strip() if 0 < line <= len(self.lines) else ""
        return f'line {line}, "{text[:90]}": {said[:200]}'


def tidy(code):
    """Without the marks around it, and with its first line at the edge."""
    lines = [
        line.rstrip()
        for line in str(code).replace("\r", "").replace("\t", "    ").split("\n")
        if not re.match(r"\s*```", line)
    ]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    edge = min((len(line) - len(line.lstrip()) for line in lines if line.strip()), default=0)
    return "\n".join(line[edge:] for line in lines)


def clock(wait):
    """The module time as far as a program may use it. Its sleep can be broken off."""
    return types.SimpleNamespace(
        time=time.perf_counter, monotonic=time.monotonic, perf_counter=time.perf_counter, sleep=wait
    )
