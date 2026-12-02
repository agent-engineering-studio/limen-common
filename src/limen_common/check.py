"""Check a text against the facts it was written from: no number invented, swapped or flipped.

The facts of a library hold every number of an answer. A text for people,
written by a template or by a language model, should quote them and nothing
else. The checker was copied in every library with diverging signatures
(``check_text`` returned ``list[Misquote]`` in rainfall-thresholds and
``list[str]`` in egms-client); this is the one signature they share:

    check_text(text, facts, *, lang="en", question="", rules=RULES) -> list[Misquote]

What differs between libraries is data, not code: the units a text may write
and the key suffixes that name them, the words that say a number goes down
or up. They live in a :class:`Rules`; :data:`RULES` is the default and
:meth:`Rules.with_units` / :meth:`Rules.with_directions` add to it.

Four checks, from the loosest:

* :func:`check_text`: every number of the text is a figure of the facts, to
  the decimals written (``145`` and ``145.2`` match 145.24; ``146`` does not),
  in its unit. A fault is ``invented`` (no fact has it), ``unit`` (a fact of
  another unit: 30.9 mm written as 30.9 mm/h) or ``rounded`` (close, but not
  the fact rounded to the decimals written: 118.1 for 118.04). From 100, a
  round number is allowed (``1,600`` for 1,603). A percentage matches a share
  (``76%`` for 0.762) or a number of a ``_pct`` key.
* :func:`check_signs`: a number said to go down (*drops by 4.0*, *scende di
  4,0*, ``-4.0``) is a negative figure of the facts, and one said to go up a
  positive one. Fault ``sign``.
* :func:`check_claims`: in the sentences of a template (:class:`Sentence`),
  each number is the one of *its* fact. Fault ``swapped``.
* :func:`fill` writes a template, and refuses to return a text that would
  fail :func:`check_text`.

Texts are in English (``lang="en"``: ``1,234.5``) or Italian (``lang="it"``:
``1.234,5``). Dates, years and clock times are not checked, nor numbers that
are in the question. Digits inside a word (``E47N19``, ``L3``) are not
numbers. Pure: no network, no model.

The check knows that a number is a fact of the right unit, not that it is
said of the right thing: "Melito got 30.9 mm" passes when 30.9 mm is the
threshold. :func:`check_claims` covers that for template sentences only.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

__all__ = [
    "RULES",
    "Fault",
    "Figure",
    "Lang",
    "Misquote",
    "Number",
    "Rules",
    "Sentence",
    "at",
    "check_claims",
    "check_signs",
    "check_text",
    "directions",
    "figures",
    "fill",
    "numbers",
]

Lang = Literal["en", "it"]
Fault = Literal["invented", "unit", "rounded", "sign", "swapped"]

#: A hyphen, a minus sign (U+2212) and an en dash, written before a number.
_MINUS = "-\u2212\u2013"


@dataclass(frozen=True, slots=True)
class Rules:
    """What a library adds to the checker, as data.

    ``units``: a unit as a text writes it -> its canonical name
    (``"millimetres per hour": "mm/h"``). ``key_units``: a fact key suffix ->
    the unit it names (``("_mm_h", "mm/h")``; the longest suffix wins).
    ``down`` and ``up``: per language, the words that say a number goes down
    or up, as regular expressions. ``strings``: whether digits inside string
    facts (``"release 2018-2022"``) count as figures.
    """

    units: Mapping[str, str] = field(default_factory=dict)
    key_units: tuple[tuple[str, str], ...] = ()
    down: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    up: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    strings: bool = True

    def with_units(
        self, units: Mapping[str, str] = {}, *, keys: Sequence[tuple[str, str]] = ()
    ) -> Rules:
        """These rules, with more units and key suffixes."""
        return replace(self, units={**self.units, **units}, key_units=(*self.key_units, *keys))

    def with_directions(
        self, *, down: Mapping[str, Sequence[str]] = {}, up: Mapping[str, Sequence[str]] = {}
    ) -> Rules:
        """These rules, with more words of descent and rise."""

        def join(
            a: Mapping[str, tuple[str, ...]], b: Mapping[str, Sequence[str]]
        ) -> dict[str, tuple[str, ...]]:
            return {k: (*a.get(k, ()), *b.get(k, ())) for k in {*a, *b}}

        return replace(self, down=join(self.down, down), up=join(self.up, up))

    def unit_of_key(self, key: str) -> str | None:
        """The unit a fact key names by its suffix, or ``None``."""
        for suffix, unit in sorted(self.key_units, key=lambda p: len(p[0]), reverse=True):
            if key.endswith(suffix):
                return unit
        return None


RULES = Rules(
    units={
        "mm/h": "mm/h",
        "mm h-1": "mm/h",
        "millimetres per hour": "mm/h",
        "millimeters per hour": "mm/h",
        "mm/year": "mm/a",
        "mm/anno": "mm/a",
        "mm/a": "mm/a",
        "mm": "mm",
        "millimetres": "mm",
        "millimeters": "mm",
        "millimetri": "mm",
        "km²": "km2",
        "km2": "km2",
        "km": "km",
        "ha": "ha",
        "m³/s": "m3/s",
        "m3/s": "m3/s",
        "m": "m",
        "metres": "m",
        "meters": "m",
        "metri": "m",
        "hours": "h",
        "hour": "h",
        "ore": "h",
        "h": "h",
        "days": "d",
        "day": "d",
        "giorni": "d",
        "°C": "Cel",
        "%g": "%g",
        "%": "%",
    },
    key_units=(
        ("_mm_h", "mm/h"),
        ("_mm_per_hour", "mm/h"),
        ("_mm_per_year", "mm/a"),
        ("_mm", "mm"),
        ("_km2", "km2"),
        ("_km", "km"),
        ("_ha", "ha"),
        ("_m3_s", "m3/s"),
        ("_m", "m"),
        ("_h", "h"),
        ("_hours", "h"),
        ("_days", "d"),
        ("_c", "Cel"),
        ("_pct", "%"),
        ("_percent", "%"),
        ("_pctg", "%g"),
    ),
    down={
        "en": (
            r"goes down",
            r"going down",
            r"went down",
            r"drops?",
            r"dropping",
            r"dropped",
            r"falls?",
            r"falling",
            r"fell",
            r"decreases?",
            r"decreasing",
            r"down by",
            r"lowers?",
            r"lowering",
        ),
        "it": (
            r"scende",
            r"scendono",
            r"cala",
            r"calano",
            r"diminuisce",
            r"diminuiscono",
            r"si abbassa",
            r"si abbassano",
            r"in calo",
            r"in discesa",
        ),
    },
    up={
        "en": (
            r"goes up",
            r"going up",
            r"went up",
            r"rises?",
            r"rising",
            r"rose",
            r"increases?",
            r"increasing",
            r"up by",
            r"grows?",
            r"growing",
        ),
        "it": (
            r"sale",
            r"salgono",
            r"cresce",
            r"crescono",
            r"aumenta",
            r"aumentano",
            r"si alza",
            r"si alzano",
            r"in aumento",
            r"in salita",
        ),
    },
)
"""The default rules: the units of the Limen libraries and the plain words of
descent and rise. A library adds its own (``sinks``, ``subsidenza``, ``west``)
with :meth:`Rules.with_directions`."""


@dataclass(frozen=True, slots=True)
class Number:
    """A number as written: its text, value, decimals, sign, percent and unit."""

    text: str
    value: float
    decimals: int
    sign: int  # -1, +1 when written; 0 when not
    percent: bool
    unit: str | None
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class Figure:
    """A number of the facts: where it is (a dotted path), its value and its unit."""

    key: str
    value: float
    unit: str | None


@dataclass(frozen=True, slots=True)
class Misquote:
    """A number of the text that is not a fact as written.

    ``said`` is the piece of text, ``fault`` what is wrong, ``unit`` the unit
    written with it, ``key`` the fact it is closest to or said of (a dotted
    path, ``""`` when none) and ``fact`` what that fact holds.
    """

    said: str
    fault: Fault
    unit: str | None = None
    key: str = ""
    fact: Any = None

    def __str__(self) -> str:
        if self.fault == "invented":
            return f"«{self.said}»: no fact has this number"
        if self.fault == "sign":
            return f"«{self.said}»: the facts give it the other sign ({self.fact})"
        return f"«{self.said}»: {self.fault}, {self.key} is {self.fact}"


_EN = r"(?<![\w.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
_IT = r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)"
_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december|"
    "gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre"
)
_DATES = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?)?"
    r"|\b\d{1,2}:\d{2}\b|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"
    rf"|\b\d{{1,2}}\s+(?:{_MONTHS})(?:\s+\d{{4}})?\b|\b(?:19|20)\d{{2}}\b",
    re.IGNORECASE,
)
_DIGITS = re.compile(r"\d+(?:\.\d+)?")


def _pattern(lang: Lang, rules: Rules) -> re.Pattern[str]:
    units = "|".join(re.escape(u) for u in sorted(rules.units, key=len, reverse=True))
    suffix = r"(?:st|nd|rd|th)?" if lang == "en" else r"(?:°|ª|º)?"
    # The unit may touch the number (42mm); with no unit, the number ends at a word
    # boundary, so digits inside an identifier (E47N19, L3) are not numbers.
    tail = rf"(?:\s?(?P<unit>{units})(?![\w/²³])|(?!\w))" if units else r"(?P<unit>(?!))?(?!\w)"
    return re.compile(rf"{_EN if lang == 'en' else _IT}{suffix}{tail}", re.IGNORECASE)


def _blank(text: str) -> str:
    """Dates, times and years blanked out (same length, so positions hold)."""
    return _DATES.sub(lambda m: " " * len(m.group()), text.replace("**", "  "))


def numbers(text: str, lang: Lang = "en", *, rules: Rules = RULES) -> list[Number]:
    """The numbers of a text, in order; dates, years and clock times left out."""
    plain = _blank(text)
    units = {k.lower(): v for k, v in rules.units.items()}
    out = []
    for m in _pattern(lang, rules).finditer(plain):
        raw = m.group(1)
        digits = raw.replace(".", "").replace(",", ".") if lang == "it" else raw.replace(",", "")
        sign = 0
        start = m.start()
        if start and plain[start - 1] in _MINUS + "+":
            before = plain[start - 2] if start >= 2 else " "
            if not (before.isalnum() or before in "._/"):
                sign = 1 if plain[start - 1] == "+" else -1
                start -= 1
        written = m.group("unit")
        unit = units[written.lower()] if written else None
        out.append(
            Number(
                text=text[start : m.end()].strip(),
                value=float(digits),
                decimals=len(digits.partition(".")[2]),
                sign=sign,
                percent=unit == "%",
                unit=unit,
                start=start,
                end=m.end(),
            )
        )
    return out


def figures(facts: Any, *, rules: Rules = RULES, path: str = "") -> Iterator[Figure]:
    """Every number of a tree of facts, with its path and the unit its key names.

    Booleans, ``None`` and ``NaN`` are not numbers. With ``rules.strings``, the
    digits inside a string are figures too (unitless).
    """
    if isinstance(facts, bool) or facts is None:
        return
    if isinstance(facts, int | float):
        if math.isfinite(facts):
            yield Figure(path, float(facts), rules.unit_of_key(path.rsplit(".", 1)[-1]))
    elif isinstance(facts, str):
        if rules.strings:
            yield from (Figure(path, float(d), None) for d in _DIGITS.findall(facts))
    elif isinstance(facts, Mapping):
        for key, value in facts.items():
            yield from figures(value, rules=rules, path=f"{path}.{key}" if path else str(key))
    elif isinstance(facts, list | tuple):
        for i, value in enumerate(facts):
            yield from figures(value, rules=rules, path=f"{path}.{i}" if path else str(i))


def at(facts: Any, key: str) -> Any:
    """The fact at a dotted path (list positions as numbers); ``None`` when there is none."""
    for part in key.split("."):
        if isinstance(facts, Mapping) and part in facts:
            facts = facts[part]
        elif isinstance(facts, list | tuple) and part.isdigit() and int(part) < len(facts):
            facts = facts[int(part)]
        else:
            return None
    return facts


def _agrees(n: Number, fact: float) -> bool:
    """Is ``fact`` the number ``n`` to the decimals written (sign aside)?"""
    fact = abs(fact)
    if round(fact, n.decimals) == n.value:
        return True
    if n.decimals == 0 and n.value >= 100:
        # A round number: 1,600 for 1,603. Only from 100: below it, "20" for 15.3 would pass.
        whole = str(int(n.value))
        zeros = len(whole) - len(whole.rstrip("0"))
        return zeros > 0 and round(fact, -zeros) == n.value
    return False


def _share(n: Number, fact: float) -> bool:
    """A percentage written for a share: 76% for 0.762."""
    return n.percent and abs(fact) <= 1 and round(abs(fact) * 100, n.decimals) == n.value


def _fits(n: Number, f: Figure) -> bool:
    """The unit written fits the fact: none written, the same, or a percentage of a share."""
    return n.unit is None or f.unit == n.unit or (n.percent and f.unit is None)


def check_text(
    text: str, facts: Any, *, lang: Lang = "en", question: str = "", rules: Rules = RULES
) -> list[Misquote]:
    """The numbers of ``text`` that are not facts of their unit. Empty: faithful.

    Numbers written in ``question`` are allowed: an answer may repeat them.
    """
    known = list(figures(facts, rules=rules))
    asked = {n.value for n in numbers(question, lang, rules=rules)}
    found: list[Misquote] = []
    for n in numbers(text, lang, rules=rules):
        if n.value in asked:
            continue
        if any(_fits(n, f) and (_agrees(n, f.value) or _share(n, f.value)) for f in known):
            continue
        other = [f for f in known if f.unit not in (None, n.unit) and _agrees(n, f.value)]
        if other:
            found.append(Misquote(n.text, "unit", n.unit, other[0].key, other[0].value))
            continue
        step = 10.0 ** (-n.decimals) + 1e-9
        near = [f for f in known if _fits(n, f) and abs(abs(f.value) - n.value) <= step]
        if near:
            found.append(Misquote(n.text, "rounded", n.unit, near[0].key, near[0].value))
            continue
        found.append(Misquote(n.text, "invented", n.unit))
    return found


def directions(text: str, lang: Lang = "en", *, rules: Rules = RULES) -> list[int]:
    """For each number of :func:`numbers`, the direction the text gives it.

    -1 when a minus sign is written before it or a word of descent comes
    right before it (*drops by*, *scende di*); +1 with ``+`` or a word of
    rise; 0 otherwise, and for percentages.
    """
    plain = _blank(text)
    link = (
        r"(?:\s+(?:by|of|at|about|around|some|nearly|almost))*\s+"
        if lang == "en"
        else r"(?:\s+(?:di|a|circa|quasi|sui|intorno a|oltre))*\s+"
    )
    claims: dict[int, int] = {}
    for words, sign in ((rules.down.get(lang, ()), -1), (rules.up.get(lang, ()), 1)):
        if not words:
            continue
        verbs = "|".join(words)
        for m in re.finditer(rf"\b(?:{verbs}){link}(?=[{_MINUS}+]?\d)", plain, re.IGNORECASE):
            claims[m.end()] = sign
    return [
        0 if n.percent else n.sign or claims.get(n.start, 0)
        for n in numbers(text, lang, rules=rules)
    ]


def check_signs(
    text: str, facts: Any, *, lang: Lang = "en", rules: Rules = RULES
) -> list[Misquote]:
    """Numbers said to go down that the facts hold only as rising, and the reverse.

    A number with no direction is not read. Strings in the facts (dates,
    names) are left out: they have no sign.
    """
    numeric = list(figures(facts, rules=replace(rules, strings=False)))
    out = []
    for n, claimed in zip(
        numbers(text, lang, rules=rules), directions(text, lang, rules=rules), strict=True
    ):
        if not claimed:
            continue
        # Only facts of the unit written: a -4 mm displacement says nothing of a 4 mm/a velocity.
        matching = [f for f in numeric if _fits(n, f) and _agrees(n, f.value)]
        if matching and not any(f.value == 0 or (f.value > 0) == (claimed > 0) for f in matching):
            start = max(0, text.rfind(" ", 0, max(0, n.start - 12)))
            said = text[start : n.end].strip()
            found = matching[0]
            out.append(Misquote(said, "sign", n.unit, found.key, found.value))
    return out


# Templates: sentences that name their fact.


@dataclass(frozen=True, slots=True)
class Sentence:
    """A sentence of a template: its text in each language, and when it applies.

    Holes are ``{key|fmt}``: a dotted path into the facts and a format
    (``signed``, ``one``, ``two``, ``five``, ``pct``, ``int``, ``date``).
    ``{name}`` holes are words, given to :func:`fill` as ``words``.
    """

    en: str
    it: str
    when: Callable[[Mapping[str, Any]], bool] = lambda _: True


_HOLE = re.compile(r"\{(?P<key>[\w.]+)\|(?P<fmt>\w+)\}")
_WORD = re.compile(r"\{(\w+)\}")
_VALUE = r"([\u2212+\-]?[\d.,]*\d\s?%?)"


def _format(value: Any, fmt: str, lang: Lang) -> str:
    if fmt == "date":
        return str(value)
    number = float(value)
    text = {
        "signed": f"{number:+.1f}" if round(number, 1) else "0.0",
        "one": f"{number:.1f}",
        "two": f"{number:.2f}",
        "five": f"{number:.5f}",
        "pct": f"{number * 100:.0f}%",
        "int": f"{number:,.0f}",
    }[fmt]
    if lang == "it":
        text = text.replace(",", "\0").replace(".", ",").replace("\0", ".")
        text = text.replace("%", " %")
    return text


def fill(
    sentences: Sequence[Sentence],
    facts: Mapping[str, Any],
    lang: Lang = "en",
    *,
    words: Mapping[str, str] | None = None,
    rules: Rules = RULES,
) -> str:
    """The answer in words, from a template: every number is one of the facts.

    :class:`ValueError` if the text would quote a number the facts do not
    hold (a bug of the template, never shipped): it is checked before it is
    returned.
    """
    words = words or {}
    out = []
    for sentence in sentences:
        if not sentence.when(facts):
            continue
        text = _HOLE.sub(
            lambda m: _format(at(facts, m["key"]), m["fmt"], lang), getattr(sentence, lang)
        )
        out.append(_WORD.sub(lambda m: words[m[1]], text))
    text = " ".join(out)
    wrong = check_text(text, facts, lang=lang, rules=rules)
    if wrong:
        raise ValueError(f"the template quotes numbers not in the facts: {[str(w) for w in wrong]}")
    return text


def check_claims(
    text: str,
    facts: Mapping[str, Any],
    sentences: Sequence[Sentence],
    *,
    lang: Lang = "en",
    rules: Rules = RULES,
) -> list[Misquote]:
    """In the sentences of a template, the numbers that are not the one of their fact.

    A sentence written in other words is not read: a model that rephrases
    goes through :func:`check_text` and :func:`check_signs` only.
    """
    out = []
    plain = text.replace("**", "")
    for sentence in sentences:
        template = _WORD.sub(lambda m: "\0" + m[1], getattr(sentence, lang))
        holes = list(_HOLE.finditer(template))
        if not holes:
            continue
        pattern, last = "", 0
        for hole in holes:
            value = r"(\d{4}-\d\d-\d\d)" if hole["fmt"] == "date" else _VALUE
            pattern += _loose(template[last : hole.start()]) + value
            last = hole.end()
        pattern += _loose(template[last:].rstrip("."))
        for found in re.finditer(pattern, plain):
            for token, hole in zip(found.groups(), holes, strict=True):
                fact = at(facts, hole["key"])
                if hole["fmt"] == "date":
                    ok = token.strip() == str(fact)
                else:
                    ok = _equal(token, fact, hole["fmt"], lang, rules)
                if not ok:
                    out.append(Misquote(found.group().strip(), "swapped", None, hole["key"], fact))
    return out


def _loose(piece: str) -> str:
    """A piece of template as a pattern: the words of a ``{name}`` match any words."""
    parts = re.split(r"\0\w+", piece)
    return r"[^.;:]*?".join(re.escape(p) for p in parts)


def _equal(token: str, fact: Any, fmt: str, lang: Lang, rules: Rules) -> bool:
    if fact is None or isinstance(fact, bool):
        return False
    found = numbers(token.replace("\u2212", "-"), lang, rules=rules)
    if len(found) != 1:
        return False
    n = found[0]
    value = float(fact) * (100 if fmt == "pct" else 1)
    if not _agrees(n, value):
        return False
    return not (n.sign and value and (n.sign > 0) != (value > 0))
