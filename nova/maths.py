"""Mathematics from spoken or typed questions, with working steps.

A question is only treated as mathematics when every part of it is a number, an operator, a known
function or a single-letter variable. Nothing else ever reaches SymPy's parser.
"""

import math
import re
import statistics
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as TooSlow

import sympy
from sympy.parsing.sympy_parser import (
    convert_xor,
    factorial_notation,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

from .text import Reply, digits, number


class MathError(Exception):
    """Something the student should hear, such as a division by zero."""


def _log10(value, **options):
    return sympy.log(value, **options) / sympy.log(10)


FUNCTIONS = {
    "sin": sympy.sin, "cos": sympy.cos, "tan": sympy.tan, "sec": sympy.sec, "csc": sympy.csc, "cosec": sympy.csc,
    "cot": sympy.cot, "asin": sympy.asin, "acos": sympy.acos, "atan": sympy.atan, "sinh": sympy.sinh,
    "cosh": sympy.cosh, "tanh": sympy.tanh, "sqrt": sympy.sqrt, "cbrt": sympy.cbrt, "exp": sympy.exp,
    "ln": sympy.log, "log": _log10, "abs": sympy.Abs, "floor": sympy.floor, "ceil": sympy.ceiling,
}  # fmt: skip
NAMES = {
    **FUNCTIONS, "pi": sympy.pi, "e": sympy.E, "i": sympy.I, "oo": sympy.oo,
    **{letter: sympy.Symbol(letter) for letter in "abcdfghjklmnopqrstuvwxyz"},
}  # fmt: skip
# Only what the parser itself writes into its generated code.
PARSER_GLOBALS = {
    "__builtins__": {}, "Symbol": sympy.Symbol, "Integer": sympy.Integer, "Float": sympy.Float,
    "Rational": sympy.Rational, "factorial": sympy.factorial, "Mod": sympy.Mod,
    "Add": sympy.Add, "Mul": sympy.Mul, "Pow": sympy.Pow,
}  # fmt: skip
TRANSFORMS = (*standard_transformations, factorial_notation, convert_xor, implicit_multiplication_application)
TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?|\.\d+)|([a-z]+)|([-+*/^()!,%]))")
MAX_DIGITS = 3000
NUM = r"-?\d+(?:\.\d+)?"

WORDS = [
    (r"\bwhole square(?:d)?\b", "^2"), (r"\bwhole cube(?:d)?\b", "^3"),
    (r"\bsquared\b|²", "^2"), (r"\bcubed\b|³", "^3"),
    (r"\b(?:raised )?to the power(?: of)?\b|\braised to\b|\bpower\b", "^"),
    (r"\b([a-z0-9]) square\b", r"\1^2"), (r"\b([a-z0-9]) cube\b", r"\1^3"),
    (r"\b(?:the )?square root of\b|√", " sqrt "), (r"\b(?:the )?cube root of\b", " cbrt "),
    (r"\b(?:the )?square of ([a-z0-9.]+)", r"(\1)^2"), (r"\b(?:the )?cube of ([a-z0-9.]+)", r"(\1)^3"),
    (r"\b(?:the )?factorial of (\d+)", r"\1!"), (r"\b(\d+) factorial\b", r"\1!"),
    (rf"({NUM})\s*(?:%|percent|per cent)\s+of\b", r"\1/100*"),
    (rf"({NUM})\s*(?:%|percent|per cent)(?!\w)", r"(\1/100)"),
    (r"\bmultiplied by\b|\bmultiply by\b|\btimes\b|\binto\b|[×·]", "*"),
    (r"\bdivided by\b|\bdivide by\b|\bover\b|\bupon\b|÷", "/"),
    (r"\bplus\b", "+"), (r"\bminus\b|\bnegative\b|[−–—]", "-"),
    (r"\bmod(?:ulo|ulus)?\b", "%"), (r"\b(?:log base 10|log10)\b(?: of)?", "log"), (r"\bnatural log\b", "ln"),
    (r"\b(?:sine)\b", "sin"), (r"\b(?:cosine)\b", "cos"), (r"\b(?:tangent)\b", "tan"),
    (r"\b(?:arc|inverse )(sin|cos|tan)\b", r"a\1"),
    (r"\bopen bracket\b", "("), (r"\bclose(?:d)? bracket\b", ")"), (r"\binfinity\b|∞", "oo"), (r"π", "pi"),
    (r"\*\*", "^"),
]  # fmt: skip


def symbols_from_words(text: str) -> str:
    text = digits(text.lower())
    text = re.sub(
        r"\bsum of (.+?) and (\S+)|\bproduct of (.+?) and (\S+)|\bdifference (?:between|of) (.+?) and (\S+)",
        lambda m: f"{m[1]} + {m[2]}" if m[1] else f"{m[3]} * {m[4]}" if m[3] else f"{m[5]} - {m[6]}",
        text,
    )
    text = re.sub(rf"\bsubtract ({NUM}) from ({NUM})", r"\2 - \1", text)
    text = re.sub(rf"\badd ({NUM}) (?:and|to|with) ({NUM})", r"\1 + \2", text)
    text = re.sub(rf"\bmultiply ({NUM}) (?:and|by|with) ({NUM})", r"\1 * \2", text)
    text = re.sub(rf"\bdivide ({NUM}) by ({NUM})", r"\1 / \2", text)
    for pattern, symbol in WORDS:
        text = re.sub(pattern, symbol, text)
    # sin of 30 degrees, sqrt 144, log of (x + 1)
    names = "|".join(sorted(FUNCTIONS, key=len, reverse=True))
    text = re.sub(rf"\b({names})\s+of\b", r"\1 ", text)
    text = re.sub(r"(\d+(?:\.\d+)?|\b[a-z]\b)\s*(?:degrees?|deg|°)", r"(\1*pi/180)", text)
    text = re.sub(rf"\b({names})\s*(\d+(?:\.\d+)?)(?![\d.(])", r"\1(\2)", text)
    return re.sub(r"\s+", " ", text).strip()


def _tokens(text: str) -> list[str]:
    tokens, at = [], 0
    text = text.strip()
    while at < len(text):
        match = TOKEN.match(text, at)
        if not match:
            raise ValueError(f"not mathematics: {text[at : at + 12]}")
        word = match[2]
        if word and word not in NAMES:
            if len(word) <= 3 and word not in ("the", "and", "for", "of", "is", "to", "a") and set(word) <= set("xyz"):
                tokens.extend(word)  # xy means x times y
            else:
                raise ValueError(f"unknown word: {word}")
        else:
            tokens.append(match[0].strip())
        at = match.end()
    return tokens


def _size(expr) -> float:
    """Roughly how many digits a number would have, so that 9^9^9 is refused instead of freezing."""
    if expr.is_Integer or expr.is_Rational or expr.is_Float:
        value = abs(float(expr)) if abs(expr) < 1e300 else 1e300
        return math.log10(value) if value > 1 else 0.0
    parts = [_size(arg) for arg in expr.args]
    if isinstance(expr, sympy.Pow):
        power = 10 ** min(parts[1], 12)
        size = max(parts[0], 0.3 if parts[0] else 0) * power
    elif isinstance(expr, sympy.factorial):
        size = 10 ** min(parts[0], 12) * max(parts[0], 1)
    elif isinstance(expr, sympy.Mul):
        size = sum(parts)
    else:
        size = max(parts, default=0)
    if size > MAX_DIGITS:
        raise MathError("That number is too large for me to write out.")
    return size


def parse(text: str):
    tokens = _tokens(text)
    if not tokens:
        raise ValueError("empty")
    source = " ".join(tokens)
    options = {"local_dict": dict(NAMES), "global_dict": dict(PARSER_GLOBALS), "transformations": TRANSFORMS}
    try:
        _size(parse_expr(source, evaluate=False, **options))
        result = parse_expr(source, **options)
    except MathError:
        raise
    except ZeroDivisionError as error:
        raise MathError("You cannot divide by zero.") from error
    except Exception as error:
        raise ValueError(str(error)) from error
    if not isinstance(result, sympy.Expr):
        raise ValueError("not an expression")
    if result.has(sympy.zoo, sympy.nan):
        raise MathError("That is not defined. You cannot divide by zero.")
    return result


def nice(expr) -> str:
    """Write an expression the way a student would type it."""
    if expr.is_number and expr.is_real:
        if expr.is_Integer:
            return f"{int(expr):,}" if abs(expr) < 10**15 else str(expr)
        if expr.is_Float:
            return number(float(expr))
    text = str(expr).replace("**", "^").replace("sqrt", "√").replace("pi", "π").replace("log", "ln")
    text = re.sub(r"(?<=[\d)])\*(?=[a-z(√π])", "", re.sub(r"(?<=[a-z])\*(?=[a-z(])", "", text)).replace("*", " × ")
    return re.sub(r"(?<=[\dxyzt)])(?=(?:a?(?:sin|cos|tan)h?|sec|csc|cot|ln|exp)\()", " ", text)


def spoken(expr) -> str:
    text = re.sub(r"\) (?=[a-z]+\()", ") times ", nice(expr))
    for symbol, word in (
        ("^2", " squared"), ("^3", " cubed"), ("^", " to the power "), ("√", "square root of "), ("π", "pi"),
        ("/", " over "), ("×", "times"), (")(", ") times ("), (" - ", " minus "), (" + ", " plus "),
    ):  # fmt: skip
        text = text.replace(symbol, word)
    return re.sub(r"^-", "minus ", re.sub(r"[()]", " ", text)).replace("  ", " ").strip()


def _decimal(expr) -> str:
    """The value as a decimal, when the exact form is not already one."""
    if expr.is_number and not expr.is_Integer and expr.is_real and not expr.is_Float:
        return number(float(expr.evalf()))
    return ""


def _tex(expr) -> str:
    return sympy.latex(expr, ln_notation=True)


def _reply(say: str, steps: list[str], answer: str, **data) -> Reply:
    show = "\n\n".join([*steps, f"**Answer:** {answer}"])
    return Reply(say, show, "maths", data)


def _value_reply(expr, question: str) -> Reply:
    simple = sympy.nsimplify(expr) if expr.is_number and expr.has(sympy.Float) and "." not in question else expr
    if simple.is_number:
        simple = sympy.simplify(simple) if not simple.is_Rational and not simple.is_Float else simple
    else:
        simple = sympy.simplify(simple)
    if simple.is_Integer and len(str(simple)) > 40:
        text = str(simple)
        return _reply(f"The answer has {len(text)} digits. I have written it on the screen.", [], f"`{text}`")
    decimal = _decimal(simple)
    if simple.is_Rational and not simple.is_Integer:
        exact = f"${_tex(simple)}$ "
        # A division typed with decimals or a clean decimal reads better as a decimal.
        spoken_value = decimal
        return _reply(f"The answer is {spoken_value}.", [], f"{exact}= {decimal}")
    if decimal:
        return _reply(f"The answer is about {decimal}.", [f"Exact value: ${_tex(simple)}$"], decimal)
    if simple.is_Float:
        return _reply(f"The answer is {nice(simple)}.", [], nice(simple))
    if simple.is_number and simple.is_real:
        return _reply(f"The answer is {nice(simple)}.", [], nice(simple))
    return _reply(f"The answer is {spoken(simple)}.", [], f"${_tex(simple)}$")


# Equations


def _equation(text: str):
    text = re.sub(r"\bis equal to\b|\bequal to\b|\bequals\b|\bequal\b", "=", text)
    if text.count("=") != 1:
        raise ValueError("one equals sign expected")
    left, right = (parse(symbols_from_words(side)) for side in text.split("="))
    return left, right


def _solve(text: str) -> Reply:
    text = re.sub(r"\s+for [a-z]$", "", text.strip())
    pieces = [piece for piece in re.split(r"\s*(?:,|;|\band\b)\s*", text) if piece]
    if len(pieces) > 1 and all(re.search(r"=|\bequals?\b", piece) for piece in pieces):
        return _solve_system([_equation(piece) for piece in pieces])
    if not re.search(r"=|\bequals?\b", text):
        text += " = 0"
    left, right = _equation(text)
    expr = sympy.expand(left - right)
    letters = sorted(expr.free_symbols, key=str)
    if not letters:
        same = sympy.simplify(expr) == 0
        return _reply("Yes, both sides are equal." if same else "No, the two sides are not equal.", [], str(same))
    x = sympy.Symbol("x") if sympy.Symbol("x") in letters else letters[0]
    steps = [f"The equation is ${_tex(left)} = {_tex(right)}$"]
    answers = sympy.solve(expr, x)
    degree = sympy.Poly(expr, x).degree() if expr.is_polynomial(x) else 0
    if degree == 1 and len(letters) == 1:
        a, b = expr.coeff(x, 1), expr.coeff(x, 0)
        steps += [f"Move everything together: ${_tex(a * x)} = {_tex(-b)}$", f"Divide both sides by ${_tex(a)}$"]
    elif degree == 2 and len(letters) == 1:
        a, b, c = (expr.coeff(x, power) for power in (2, 1, 0))
        root = b**2 - 4 * a * c
        steps += [
            f"Write it as ${_tex(expr)} = 0$, so $a = {_tex(a)}$, $b = {_tex(b)}$, $c = {_tex(c)}$",
            f"Discriminant: $b^2 - 4ac = {_tex(root)}$, so the roots are "
            + ("real and different" if root > 0 else "real and equal" if root == 0 else "complex"),
        ]
        if (factored := sympy.factor(expr)).is_Mul or factored.is_Pow:
            steps.append(f"Factors: ${_tex(factored)} = 0$")
        steps.append(rf"Formula: ${x} = \frac{{-b \pm \sqrt{{b^2 - 4ac}}}}{{2a}}$")
    if not answers:
        return _reply("This equation has no solution that I can find.", steps, "no solution found")
    shown = ", ".join(
        f"${x} = {_tex(answer)}$" + (f" ≈ {decimal}" if (decimal := _decimal(answer)) else "") for answer in answers
    )
    said = " or ".join(f"{x} equals {spoken(answer)}" for answer in answers[:4])
    return _reply(said[0].upper() + said[1:] + ".", steps, shown)


def _solve_system(equations: list) -> Reply:
    letters = sorted(set().union(*((left - right).free_symbols for left, right in equations)), key=str)
    steps = ["The equations are " + " and ".join(f"${_tex(left)} = {_tex(right)}$" for left, right in equations)]
    answers = sympy.solve([left - right for left, right in equations], letters, dict=True)
    if not answers:
        return _reply("These equations have no common solution.", steps, "no solution")
    shown = " or ".join(", ".join(f"${key} = {_tex(value)}$" for key, value in answer.items()) for answer in answers)
    said = " or ".join(", ".join(f"{key} equals {spoken(value)}" for key, value in answer.items()) for answer in answers)
    return _reply(said + ".", steps, shown)


# Calculus and algebra


def _variable(expr):
    return sympy.Symbol("x") if not expr.free_symbols else min(expr.free_symbols, key=lambda s: (str(s) != "x", str(s)))


def _derivative(match: re.Match) -> Reply:
    expr = parse(symbols_from_words(match["body"]))
    x = sympy.Symbol(match["var"]) if match["var"] else _variable(expr)
    result = sympy.simplify(sympy.diff(expr, x))
    steps = [rf"$\frac{{d}}{{d{x}}}\left({_tex(expr)}\right)$"]
    if expr.is_Add:
        steps.append("Differentiate each term: " + ", ".join(f"${_tex(t)} \\to {_tex(sympy.diff(t, x))}$" for t in expr.args))
    return _reply(f"The derivative is {spoken(result)}.", steps, f"${_tex(result)}$")


def _integral(match: re.Match) -> Reply:
    body = re.sub(r"\s*\bd([a-z])$", "", match["body"])
    expr = parse(symbols_from_words(body))
    x = _variable(expr)
    if match["low"]:
        low, high = (parse(symbols_from_words(match[side])) for side in ("low", "high"))
        inner = sympy.integrate(expr, x)
        result = sympy.simplify(sympy.integrate(expr, (x, low, high)))
        if result.has(sympy.Integral):
            result = result.evalf()
        steps = [
            rf"$\int_{{{_tex(low)}}}^{{{_tex(high)}}} {_tex(expr)}\,d{x}$",
            rf"$= \left[{_tex(inner)}\right]_{{{_tex(low)}}}^{{{_tex(high)}}}$",
        ]
        decimal = _decimal(result)
        return _reply(
            f"The integral is {decimal and 'about ' + decimal or spoken(result)}.",
            steps, f"${_tex(result)}$" + (f" ≈ {decimal}" if decimal else ""),
        )  # fmt: skip
    result = sympy.integrate(expr, x)
    if result.has(sympy.Integral):
        raise MathError("I could not find a simple formula for that integral.")
    return _reply(f"The integral is {spoken(result)}, plus C.", [rf"$\int {_tex(expr)}\,d{x}$"], f"${_tex(result)} + C$")


def _limit(match: re.Match) -> Reply:
    expr, target = parse(symbols_from_words(match["body"])), parse(symbols_from_words(match["to"]))
    x = sympy.Symbol(match["var"])
    result = sympy.limit(expr, x, target)
    return _reply(
        f"The limit is {'infinity' if result == sympy.oo else spoken(result)}.",
        [rf"$\lim_{{{x} \to {_tex(target)}}} {_tex(expr)}$"], f"${_tex(result)}$",
    )  # fmt: skip


def _algebra(match: re.Match) -> Reply:
    word, expr = match["verb"].lower(), parse(symbols_from_words(match["body"]))
    if word.startswith("factor") and expr.is_Integer:
        return _prime_factors(int(expr))
    result = {"f": sympy.factor, "e": sympy.expand, "s": sympy.simplify}[word[0]](expr)
    return _reply(f"The answer is {spoken(result)}.", [f"Start with ${_tex(expr)}$"], f"${_tex(result)}$")


def _prime_factors(value: int) -> Reply:
    if not 1 < value < 10**15:
        raise MathError("Give me a whole number from 2 up to 15 digits.")
    factors = sympy.factorint(value)
    tex = r" \times ".join(f"{p}^{{{n}}}" if n > 1 else str(p) for p, n in factors.items())
    said = " times ".join(f"{p} to the power {n}" if n > 1 else str(p) for p, n in factors.items())
    extra = "It is a prime number." if factors == {value: 1} else f"Its prime factors are {said}."
    return _reply(f"{value:,}: {extra}", [], f"${value} = {tex}$")


# Numbers


def _numbers(text: str) -> list[float]:
    return [float(value) for value in re.findall(NUM, digits(text))]


def _exact(values: list[float]) -> list[int]:
    if len(values) < 2 or any(value != int(value) for value in values):
        raise ValueError("whole numbers expected")
    return [int(value) for value in values]


def _common(match: re.Match) -> Reply:
    values = _exact(_numbers(match["body"]))
    lcm = match["what"].lower() in ("lcm", "least common multiple", "lowest common multiple")
    result = math.lcm(*values) if lcm else math.gcd(*values)
    steps = [
        f"${value} = " + r" \times ".join(f"{p}^{{{n}}}" for p, n in sympy.factorint(value).items()) + "$"
        for value in values if 1 < value < 10**12
    ]  # fmt: skip
    name = "LCM" if lcm else "HCF"
    return _reply(f"The {name} is {result:,}.", steps, f"{name} = {result:,}")


def _is_prime(match: re.Match) -> Reply:
    value = int(match["n"])
    if sympy.isprime(value):
        return _reply(f"Yes, {value} is a prime number.", [], f"{value} is prime")
    if value < 2:
        return _reply(f"No, {value} is not a prime number.", [], "prime numbers start at 2")
    divisor = min(sympy.factorint(value))
    return _reply(f"No. {value} can be divided by {divisor}.", [], f"${value} = {divisor} \\times {value // divisor}$")


def _statistics(match: re.Match) -> Reply:
    values = _numbers(match["body"])
    if len(values) < 2:
        raise ValueError("a list is needed")
    what = match["what"].lower()
    ordered = ", ".join(number(value) for value in sorted(values))
    if what in ("mean", "average"):
        result = statistics.fmean(values)
        steps = [f"Sum = {number(sum(values))}, count = {len(values)}"]
    elif what == "median":
        result, steps = statistics.median(values), [f"In order: {ordered}"]
    elif what == "mode":
        modes = statistics.multimode(values)
        if len(modes) == len(values):
            return _reply("There is no mode, because no number repeats.", [], "no mode")
        text = " and ".join(number(mode) for mode in modes)
        return _reply(f"The mode is {text}.", [f"In order: {ordered}"], text)
    else:
        variance = statistics.pvariance(values)
        result = variance if what == "variance" else math.sqrt(variance)
        steps = [f"Mean = {number(statistics.fmean(values))}", f"Variance = {number(variance)}"]
    return _reply(f"The {what} is {number(result)}.", steps, number(result))


def _table(match: re.Match) -> Reply:
    value = int(match["n"])
    rows = "\n".join(f"| {value} × {k} | {value * k:,} |" for k in range(1, 11))
    said = ", ".join(str(value * k) for k in range(1, 11))
    return Reply(f"The table of {value}: {said}.", f"| Table of {value} | |\n|---|---|\n{rows}", "maths")


def _of_percent(match: re.Match) -> Reply:
    part, whole = float(match["a"]), float(match["b"])
    if not whole:
        raise MathError("You cannot divide by zero.")
    result = number(part / whole * 100)
    return _reply(f"It is {result} percent.", [rf"$\frac{{{part:g}}}{{{whole:g}}} \times 100$"], f"{result}%")


def _change(match: re.Match) -> Reply:
    old, new = float(match["a"]), float(match["b"])
    if not old:
        raise MathError("A change from zero has no percentage.")
    change = (new - old) / old * 100
    word = "increase" if change >= 0 else "decrease"
    result = number(abs(change))
    return _reply(f"That is a {result} percent {word}.", [rf"$\frac{{{new:g} - {old:g}}}{{{old:g}}} \times 100$"], f"{result}% {word}")


def _adjust(match: re.Match) -> Reply:
    base, percent = float(match["a"]), float(match["p"])
    up = match["way"].lower().startswith("in")
    result = number(base * (1 + (percent if up else -percent) / 100))
    return _reply(f"The answer is {result}.", [f"{percent:g}% of {number(base)} = {number(base * percent / 100)}"], result)


def _choose(match: re.Match) -> Reply:
    n, r = int(match["n"]), int(match["r"])
    if n > 1000 or r > n:
        raise MathError("I need n up to 1000, and r not larger than n.")
    order = "p" in match["how"].lower()
    result = math.perm(n, r) if order else math.comb(n, r)
    formula = rf"\frac{{{n}!}}{{({n}-{r})!}}" if order else rf"\frac{{{n}!}}{{{r}!\,({n}-{r})!}}"
    return _reply(f"The answer is {result:,}." if result < 10**15 else "The answer is on the screen.", [f"${formula}$"], f"{result:,}")


# Money


def _labelled(text: str, words: str, fallback: list[float], index: int) -> float:
    """Find '5 years' or 'rate 5' by its label; otherwise use the order the numbers were said in."""
    if found := re.search(rf"\b(?:{words})\b\s*(?:amount|of|is|=|:)*\s*({NUM})", text):
        return float(found[1])
    return fallback[index]


def _interest(text: str) -> Reply:
    text = digits(text.lower())
    values = _numbers(text)
    if len(values) < 3:
        raise MathError("Please give the principal amount, the rate and the time. For example: simple interest on 10000 at 8 percent for 3 years.")
    rate_said = re.search(rf"({NUM})\s*(?:%|percent|per cent)", text)
    time_said = re.search(rf"({NUM})\s*(years?|yrs?|months?)", text)
    rate = float(rate_said[1]) if rate_said else _labelled(text, "rate|interest rate", values, 1)
    years = float(time_said[1]) if time_said else _labelled(text, "time|period|years|duration", values, 2)
    left = list(values)
    for used in (rate, years):
        if used in left[::-1]:
            left.reverse()
            left.remove(used)
            left.reverse()
    principal = _labelled(text, "principal|sum|amount|loan", left or values, 0)
    if time_said and time_said[2].startswith("month"):
        years /= 12
    p, r, t = number(principal), number(rate), number(years)
    if "compound" in text:
        amount = principal * (1 + rate / 100) ** years
        steps = [rf"$A = P\left(1 + \frac{{r}}{{100}}\right)^t$ with P = {p}, r = {r}%, t = {t} years", f"A = {amount:,.2f}"]
        name, interest = "compound", amount - principal
    elif re.search(r"\bemi\b|\binstal", text):
        months, monthly = years * 12, rate / 1200
        emi = principal / months if not monthly else principal * monthly / (1 - (1 + monthly) ** -months)
        steps = [f"P = {p}, monthly rate = {rate / 12:.4g}%, months = {months:g}", f"Total paid = {emi * months:,.2f}"]
        return _reply(f"The monthly payment is {emi:,.2f}.", steps, f"EMI = {emi:,.2f}")
    else:
        interest = principal * rate * years / 100
        amount = principal + interest
        steps = [rf"$SI = \frac{{P \times R \times T}}{{100}}$ with P = {p}, R = {r}%, T = {t} years"]
        name = "simple"
    return _reply(
        f"The {name} interest is {interest:,.2f} and the total amount is {amount:,.2f}.",
        steps, f"interest = {interest:,.2f}, total = {amount:,.2f}",
    )  # fmt: skip


def _profit(text: str) -> Reply:
    text = digits(text.lower())
    values = _numbers(text)
    if len(values) < 2:
        raise MathError("Please give the cost price and the selling price.")
    cost = _labelled(text, "cost price|cost|cp|bought(?: it)?(?: for| at)?", values, 0)
    sold = _labelled(text, "selling price|sell price|sp|sold(?: it)?(?: for| at)?|selling", values, 1)
    if not cost:
        raise MathError("The cost price cannot be zero.")
    if sold == cost:
        return _reply("There is no profit and no loss.", [], "0")
    word, gap = ("profit" if sold > cost else "loss"), abs(sold - cost)
    percent = gap / cost * 100
    return _reply(
        f"The {word} is {number(gap)}, which is {number(percent)} percent.",
        [f"{word.title()} = {number(max(sold, cost))} − {number(min(sold, cost))}", rf"$\frac{{{gap:g}}}{{{cost:g}}} \times 100$"],
        f"{word} = {number(gap)} ({number(percent)}%)",
    )  # fmt: skip


# Shapes and units

SHAPES = {
    ("circle", "area"): ("πr²", ["radius"], lambda r: math.pi * r**2),
    ("circle", "perimeter"): ("2πr", ["radius"], lambda r: 2 * math.pi * r),
    ("square", "area"): ("a²", ["side"], lambda a: a**2),
    ("square", "perimeter"): ("4a", ["side"], lambda a: 4 * a),
    ("rectangle", "area"): ("l × b", ["length", "breadth"], lambda a, b: a * b),
    ("rectangle", "perimeter"): ("2(l + b)", ["length", "breadth"], lambda a, b: 2 * (a + b)),
    ("triangle", "area"): ("½ × b × h", ["base", "height"], lambda a, b: a * b / 2),
    ("triangle", "perimeter"): ("a + b + c", ["first side", "second side", "third side"], lambda a, b, c: a + b + c),
    ("cube", "volume"): ("a³", ["side"], lambda a: a**3),
    ("cube", "area"): ("6a²", ["side"], lambda a: 6 * a**2),
    ("cuboid", "volume"): ("l × b × h", ["length", "breadth", "height"], lambda a, b, c: a * b * c),
    ("sphere", "volume"): ("4/3 πr³", ["radius"], lambda r: 4 / 3 * math.pi * r**3),
    ("sphere", "area"): ("4πr²", ["radius"], lambda r: 4 * math.pi * r**2),
    ("cylinder", "volume"): ("πr²h", ["radius", "height"], lambda r, h: math.pi * r**2 * h),
    ("cone", "volume"): ("⅓πr²h", ["radius", "height"], lambda r, h: math.pi * r**2 * h / 3),
}


def _shape(match: re.Match) -> Reply:
    what = {"circumference": "perimeter", "surface area": "area"}.get(match["what"].lower(), match["what"].lower())
    shape = match["shape"].lower()
    if (shape, what) not in SHAPES:
        raise ValueError("unknown shape")
    formula, needs, work = SHAPES[shape, what]
    values = _numbers(match["body"])
    if needs == ["radius"] and "diameter" in match["body"].lower() and values:
        values = [values[0] / 2]
    if len(values) < len(needs):
        raise MathError(f"The formula is {formula}. Please tell me the {' and the '.join(needs)}.")
    values = [_labelled(match["body"].lower(), need, values, k) if len(needs) > 1 else values[k] for k, need in enumerate(needs)]
    result = number(work(*values))
    given = ", ".join(f"{need} = {number(value)}" for need, value in zip(needs, values, strict=True))
    return _reply(f"The {match['what'].lower()} is {result}.", [f"Formula: {formula}", given], f"{result} {'square' if what == 'area' else 'cubic' if what == 'volume' else ''} units".replace("  ", " "))


UNITS = {
    "length": {"mm": .001, "millimeter": .001, "cm": .01, "centimeter": .01, "m": 1, "meter": 1, "km": 1000, "kilometer": 1000,
               "inch": .0254, "inches": .0254, "ft": .3048, "foot": .3048, "feet": .3048, "yard": .9144, "mile": 1609.344},
    "mass": {"mg": 1e-6, "milligram": 1e-6, "g": .001, "gram": .001, "kg": 1, "kilo": 1, "kilogram": 1, "quintal": 100,
             "tonne": 1000, "ton": 1000, "pound": .45359237, "lb": .45359237, "ounce": .028349523125, "oz": .028349523125},
    "time": {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800, "year": 31557600},
    "volume": {"ml": .001, "milliliter": .001, "l": 1, "liter": 1, "gallon": 3.785411784, "cup": .2365882365},
    "area": {"square meter": 1, "square foot": .09290304, "square feet": .09290304, "acre": 4046.8564224, "hectare": 10000,
             "cent": 40.468564224, "square kilometer": 1e6},
    "speed": {"m/s": 1, "meter per second": 1, "km/h": 1 / 3.6, "kmph": 1 / 3.6, "kilometer per hour": 1 / 3.6,
              "mph": .44704, "mile per hour": .44704},
    "data": {"bit": 1 / 8, "byte": 1, "kb": 1024, "kilobyte": 1024, "mb": 1024**2, "megabyte": 1024**2, "gb": 1024**3,
             "gigabyte": 1024**3, "tb": 1024**4, "terabyte": 1024**4},
    "energy": {"joule": 1, "kilojoule": 1000, "calorie": 4.184, "kilocalorie": 4184, "kwh": 3.6e6},
}  # fmt: skip
TEMPERATURES = {"c": "c", "celsius": "c", "centigrade": "c", "f": "f", "fahrenheit": "f", "k": "k", "kelvin": "k"}


def _unit(name: str) -> tuple[str, float] | None:
    name = re.sub(r"\bdegrees?\s*", "", name.strip().lower()).replace("metre", "meter").replace("litre", "liter")
    for word in (name, re.sub(r"s\b", "", name)):
        if word in TEMPERATURES:
            return "temperature", TEMPERATURES[word]
        for kind, table in UNITS.items():
            if word in table:
                return kind, table[word]
    return None


def _convert(match: re.Match) -> Reply:
    value, source, target = float(match["n"] or 1), _unit(match["a"]), _unit(match["b"])
    if not source or not target or source[0] != target[0]:
        raise ValueError("unknown units")
    if source[0] == "temperature":
        kelvin = {"c": value + 273.15, "f": (value - 32) * 5 / 9 + 273.15, "k": value}[source[1]]
        result = {"c": kelvin - 273.15, "f": (kelvin - 273.15) * 9 / 5 + 32, "k": kelvin}[target[1]]
    else:
        result = value * source[1] / target[1]
    text = f"{number(value)} {match['a'].strip()} is {number(round(result, 9))} {match['b'].strip()}"
    return _reply(text + ".", [], text)


def _matrix(match: re.Match) -> Reply:
    rows = [[sympy.Rational(value) for value in re.findall(NUM, row)] for row in re.findall(r"\[([^\[\]]+)\]", match["body"])]
    if not rows or len(rows) > 6 or len({len(row) for row in rows}) != 1:
        raise MathError("Write the matrix like this: [[1, 2], [3, 4]]")
    matrix, what = sympy.Matrix(rows), match["what"].lower()
    if what == "transpose":
        result = matrix.T
    elif matrix.rows != matrix.cols:
        raise MathError("That needs a square matrix.")
    elif what == "determinant":
        result = matrix.det()
    elif what == "inverse":
        if matrix.det() == 0:
            raise MathError("The determinant is zero, so this matrix has no inverse.")
        result = matrix.inv()
    else:
        result = ", ".join(_tex(value) for value in matrix.eigenvals())
        return _reply("The eigenvalues are on the screen.", [f"${_tex(matrix)}$"], f"${result}$")
    said = f"The determinant is {nice(result)}." if what == "determinant" else f"The {what} is on the screen."
    return _reply(said, [f"${_tex(matrix)}$"], f"${_tex(result)}$")


def _width(expr, x) -> int:
    """How far to draw to each side, so that the crossings and turns of a polynomial fill the graph."""
    if not expr.is_polynomial(x) or sympy.degree(expr, x) < 2:
        return 10
    spots = [abs(root.real) for part in (expr, sympy.diff(expr, x)) for root in map(complex, sympy.Poly(part, x).nroots()) if abs(root.imag) < 1e-9]
    return min(50, max(3, math.ceil(max(spots, default=0) * 1.6)))


def _plot(match: re.Match) -> Reply:
    body = re.sub(r"^\s*(?:y|f\s*\(\s*x\s*\)|f of x)\s*(?:=|equals?|is)\s*", "", match["body"])
    expr = parse(symbols_from_words(body))
    x = _variable(expr)
    if len(expr.free_symbols) > 1:
        raise MathError("I can draw a graph with one variable, such as x.")
    work = sympy.lambdify(x, expr, "math")
    points = []
    width = _width(expr, x)
    for k in range(-300, 301):
        place = k / 300 * width
        try:
            y = float(work(place))
            points.append([place, y if math.isfinite(y) and abs(y) < 1e9 else None])
        except (ValueError, ZeroDivisionError, OverflowError, TypeError):
            points.append([place, None])
    if all(y is None for _, y in points):
        raise MathError("That graph has no points between minus 10 and 10.")
    return Reply("Here is the graph.", f"Graph of $y = {_tex(expr)}$", "plot", {"points": points})


ASK = r"^(?:what(?:'s| is| are)|calculate|compute|evaluate|find|work out|how much is|tell me|give me)\s+(?:the )?(?:value of |answer (?:of|to|for) |result of )?"
RULES = [
    (r"(?:plot|graph|draw)(?: the| a)?(?: graph)?(?: of)? (?P<body>.+)", _plot),
    (r"(?:differentiate|derivative of|differentiation of|d/dx(?: of)?) (?P<body>.+?)(?: with respect to (?P<var>[a-z]))?", _derivative),
    (r"(?:integrate|integral of|integration of) (?P<body>.+?)(?: with respect to [a-z])?(?: from (?P<low>.+?) to (?P<high>.+))?", _integral),
    (r"limit(?: of)? (?P<body>.+?) (?:as|when) (?P<var>[a-z]) (?:approaches|tends to|goes to|->) (?P<to>.+)", _limit),
    (r"(?:prime factors? of|prime factori[sz]ation of) (?P<n>\d+)", lambda m: _prime_factors(int(m["n"]))),
    (r"(?P<verb>factori[sz]e|factor|expand|simplify) (?P<body>.+)", _algebra),
    (r"(?P<what>hcf|gcd|gcf|lcm|highest common factor|greatest common divisor|least common multiple|lowest common multiple) (?:of )?(?P<body>.+)", _common),
    (r"(?:is )?(?P<n>\d{1,15}) (?:is )?(?:a )?prime(?: number)?(?: or not)?", _is_prime),
    (r"(?P<what>mean|average|median|mode|standard deviation|variance) (?:of )?(?P<body>[-\d.,\s]+(?:and [-\d.\s]+)?)", _statistics),
    (r"(?:multiplication )?table (?:of |for )?(?P<n>\d{1,6})|(?P<n2>\d{1,6}) (?:times )?table", lambda m: _table(m) if m["n"] else _table(re.match(r"(?P<n>\d+)", m["n2"]))),
    (rf"(?P<a>{NUM}) is what (?:percent|percentage|%) of (?P<b>{NUM})", _of_percent),
    (rf"what (?:percent|percentage|%) of (?P<b>{NUM}) is (?P<a>{NUM})", _of_percent),
    (rf"percent(?:age)? (?:change|increase|decrease) from (?P<a>{NUM}) to (?P<b>{NUM})", _change),
    (rf"(?P<way>increase|decrease) (?P<a>{NUM}) by (?P<p>{NUM})\s*(?:%|percent)", _adjust),
    (r"(?P<n>\d+) (?P<how>choose|c|p|permute) (?P<r>\d+)", _choose),
    (r"(?P<what>area|perimeter|circumference|volume|surface area) of (?:a |an |the )?(?P<shape>circle|square|rectangle|triangle|cuboid|cube|sphere|cylinder|cone)(?P<body>.*)", _shape),
    (rf"(?:convert )?(?P<n>{NUM})?\s*(?P<a>[a-z/ ]+?) (?:to|in|into) (?P<b>[a-z/ ]+)", _convert),
    (rf"how many (?P<b>[a-z/ ]+?) (?:are |is )?(?:there )?in (?:a |an |1 )?(?P<n>{NUM})?\s*(?P<a>[a-z/ ]+)", _convert),
    (r"(?P<what>determinant|inverse|transpose|eigenvalues?)(?: of)?(?: the)?(?: matrix)? (?P<body>\[.+\])", _matrix),
    (r"solve(?: the)?(?: equations?)?(?: for [a-z])? (?P<body>.+)", lambda m: _solve(m["body"])),
]  # fmt: skip


def _answer(question: str) -> Reply | None:
    text = digits(re.sub(r"\s+", " ", question.lower())).strip(" ?.")
    bare = re.sub(ASK, "", text).strip()
    bare = re.sub(r"^the ", "", bare)
    if re.search(r"\b(?:simple|compound) interest\b|\bemi\b", text) and re.search(r"\d", text):
        return _interest(text)
    if re.search(r"\b(?:profit|loss|selling price)\b", text) and len(_numbers(text)) >= 2:
        return _profit(text)
    for pattern, work in RULES:
        if match := re.fullmatch(pattern, bare):
            try:
                return work(match)
            except ValueError:
                continue
    try:
        if re.search(r"=|\bequals?\b", bare) and re.search(r"[a-z]", re.sub(r"\bequals?(?: to)?\b", "", bare)):
            return _solve(bare)
        bare = re.sub(r"\s*(?:=|\bequals?(?: to)?\b)\s*(?:what|how much|\?)?$", "", bare)
        formula = symbols_from_words(bare)
        tokens = _tokens(formula)
        has_number = any(token[0].isdigit() or token in ("pi", "e") for token in tokens)
        works = any(token in "+-*/^!%" or token in FUNCTIONS or token == "pi" for token in tokens)
        if len(tokens) < 2 or not has_number or not works:
            return None
        return _value_reply(parse(formula), formula)
    except ValueError:
        return None


_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="maths")


def answer(question: str, seconds: float = 8) -> Reply | None:
    """Answer a mathematics question, or return None when it is not one."""
    if len(question) > 300:
        return None
    try:
        return _pool.submit(_answer, question).result(timeout=seconds)
    except MathError as error:
        return Reply(str(error), kind="maths", ok=False)
    except TooSlow:
        return Reply("That is taking too long to work out. Please try a simpler form.", kind="maths", ok=False)
    except (ArithmeticError, NotImplementedError, RecursionError, TypeError, AttributeError, sympy.SympifyError):
        return None
