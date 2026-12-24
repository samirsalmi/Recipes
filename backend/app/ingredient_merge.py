"""Combine repeated ingredient lines within one recipe part.

The AI is asked never to list the same ingredient twice in one part, but it sometimes still
writes "3 eggs" and "2 eggs" in the same part. This merges such lines into one ("5 eggs").
Lines are merged only when they name the same thing, use the same unit (or metric units of the
same kind, like g and kg) and carry the same note, so "3 egg yolks" and "3 whole eggs", or
"1 lemon, zested" and "1 lemon, juiced", stay separate. Anything that doesn't parse cleanly
(ranges, "a pinch of", no amount) is left exactly as written.
"""

from __future__ import annotations

import re
from fractions import Fraction

_VULGAR = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅛": "1/8"}

# Unit spelling -> (canonical unit, factor to the kind's base unit). Units sharing a base can
# be added together; the result is written in the first line's unit.
_UNITS: dict[str, tuple[str, Fraction]] = {}


def _unit(canonical: str, factor: Fraction | int, *spellings: str) -> None:
    for s in (canonical, *spellings):
        _UNITS[s] = (canonical, Fraction(factor))


_unit("g", 1, "gram", "grams", "gr", "gramme", "grammes")
_unit("kg", 1000, "kilo", "kilos", "kilogram", "kilograms", "kilogramme", "kilogrammes")
_unit("ml", 1, "milliliter", "milliliters", "millilitre", "millilitres")
_unit("cl", 10, "centiliter", "centiliters", "centilitre", "centilitres")
_unit("l", 1000, "liter", "liters", "litre", "litres")
_UNIT_KIND = {"g": "mass", "kg": "mass", "ml": "volume", "cl": "volume", "l": "volume"}
# Units that only add to themselves.
for _name, _spellings in {
    "tsp": ("teaspoon", "teaspoons", "tsps", "c.c."),
    "tbsp": ("tablespoon", "tablespoons", "tbsps", "tbs", "c.s."),
    "cup": ("cups",),
    "oz": ("ounce", "ounces"),
    "lb": ("lbs", "pound", "pounds"),
    "clove": ("cloves",),
    "slice": ("slices",),
    "can": ("cans", "tin", "tins"),
    "pinch": ("pinches",),
    "bunch": ("bunches",),
    "sprig": ("sprigs",),
    "stick": ("sticks",),
}.items():
    _unit(_name, 1, *_spellings)

_COUNT_UNITS = {"cup", "clove", "slice", "can", "pinch", "bunch", "sprig", "stick"}

_NUMBER = r"\d+(?:[.,]\d+)?"
_AMOUNT = re.compile(rf"^(?P<amount>{_NUMBER}\s+\d+/\d+|\d+/\d+|{_NUMBER})\s*(?P<rest>.*)$")


def _amount(text: str) -> Fraction | None:
    try:
        return sum((Fraction(p.replace(",", ".")) for p in text.split()), Fraction(0))
    except (ValueError, ZeroDivisionError):
        return None


def _key_name(name: str) -> str:
    """A loose key so "Egg", "eggs" and "œufs" match their singular forms."""
    words = []
    for word in name.lower().split():
        if len(word) > 3 and word.endswith("es") and word[:-2].endswith(("ch", "sh", "ss", "x", "o")):
            word = word[:-2]
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.append(word)
    return " ".join(words)


def _parse(line: str):
    """"200 g flour, sifted" -> (Fraction(200), "g", "flour", "sifted"); None if not mergeable."""
    text = line.strip()
    for char, repl in _VULGAR.items():
        text = re.sub(rf"(\d)\s*{char}", rf"\1 {repl}", text).replace(char, repl)
    match = _AMOUNT.match(text)
    if not match:
        return None
    amount = _amount(match.group("amount"))
    rest = match.group("rest").strip()
    if amount is None or amount <= 0 or not rest or rest[0] in "-–/x×":
        return None  # a range like "2-3" or a size like "2 x 400 g"
    unit = None
    first, _, after = rest.partition(" ")
    if first.lower().rstrip(".") in _UNITS or first.lower() in _UNITS:
        canonical, factor = _UNITS.get(first.lower()) or _UNITS[first.lower().rstrip(".")]
        unit = (canonical, factor, first)
        rest = after.strip()
        if rest.lower().startswith("of "):
            rest = rest[3:].strip()
    name, _, note = rest.partition(",")
    name, note = name.strip(), note.strip()
    if not name:
        return None
    return amount, unit, name, note


def _format_amount(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    whole, part = divmod(value.numerator, value.denominator)
    if value.denominator in (2, 3, 4, 8):
        return f"{whole} {part}/{value.denominator}" if whole else f"{part}/{value.denominator}"
    return f"{float(value):.2f}".rstrip("0").rstrip(".")


def _group_key(parsed) -> tuple | None:
    _, unit, name, note = parsed
    if unit is None:
        kind = None
    else:
        kind = _UNIT_KIND.get(unit[0], unit[0])
    return (_key_name(name), kind, note.lower())


def merge_repeated(lines: list[str]) -> list[str]:
    """Merge lines for the same ingredient (same name, unit kind and note) by adding amounts.
    The merged line takes the first line's place and wording; the name is the plural one when
    either line used a plural and the total is above one. A line that appears alone is kept
    exactly as written."""
    order: list[str | tuple] = []
    groups: dict[tuple, list] = {}
    first_line: dict[tuple, str] = {}
    for line in lines:
        parsed = _parse(line)
        key = _group_key(parsed) if parsed else None
        if key is None:
            order.append(line)
        elif key in groups:
            groups[key].append(parsed)
        else:
            groups[key] = [parsed]
            first_line[key] = line
            order.append(key)
    return [
        item if isinstance(item, str)
        else first_line[item] if len(groups[item]) == 1
        else _merged_line(groups[item])
        for item in order
    ]


def _merged_line(entries: list) -> str:
    first_unit = entries[0][1]
    total = Fraction(0)
    for amount, unit, _, _ in entries:  # unit is (canonical, factor, spelling) or None
        if unit is None or first_unit is None:
            total += amount
        else:
            total += amount * unit[1] / first_unit[1]
    names = [name for _, _, name, _ in entries]
    name = names[0]
    unit_word = first_unit[2] if first_unit else ""
    if total > 1:
        plural = next((n for n in names if _key_name(n) != n.lower()), None)
        if plural:
            name = plural
        elif not first_unit:
            name = _english_plural(name)
        if first_unit:
            unit_word = next(
                (u[2] for _, u, _, _ in entries if u and u[0] == first_unit[0] and u[2].lower() != u[0]),
                unit_word,
            )
            if unit_word.lower() == first_unit[0] and first_unit[0] in _COUNT_UNITS:
                unit_word = _english_plural(unit_word)
    unit_text = f" {unit_word}" if unit_word else ""
    note = entries[0][3]
    return f"{_format_amount(total)}{unit_text} {name}" + (f", {note}" if note else "")


def _english_plural(name: str) -> str:
    """"Egg" -> "Eggs" when no line used a plural; names in other scripts are left as they are."""
    head, _, last = name.rpartition(" ")
    if not re.fullmatch(r"[A-Za-z]+", last) or last.lower().endswith("s"):
        return name
    if re.search(r"[^aeiou]y$", last, re.I):
        last = last[:-1] + "ies"
    elif re.search(r"(ch|sh|x|[^aeiou]o)$", last, re.I):
        last += "es"
    else:
        last += "s"
    return f"{head} {last}" if head else last
