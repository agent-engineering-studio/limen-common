from __future__ import annotations

from typing import Any

import pytest

from limen_common.check import (
    RULES,
    Figure,
    Misquote,
    Rules,
    Sentence,
    at,
    check_claims,
    check_signs,
    check_text,
    directions,
    figures,
    fill,
    numbers,
)

# rainfall-thresholds: units matter (mm is a total, mm/h an intensity).
RAIN = RULES.with_units({"decades": "decades", "decadi": "decades"}, keys=[("_decades", "decades")])
FACTS = {
    "strongest": {
        "duration_h": 35.0,
        "total_mm": 165.7,
        "intensity_mm_h": 4.73,
        "needed_mm": 30.9,
        "exceedance_decades": 0.73,
        "unmeasured_h": 0,
        "start": "2026-10-09T12:00:00+00:00",
    },
    "threshold": {"alpha": 8.754, "beta": 0.6449, "percentile": 5, "landslides": 1425},
    "above_threshold": True,
    "events": [{"total_mm": 2.5, "exceedance_decades": -0.65}],
}


def faults(text: str, question: str = "", lang: Any = "en") -> list[tuple[str, str]]:
    return [
        (m.said, m.fault) for m in check_text(text, FACTS, question=question, lang=lang, rules=RAIN)
    ]


def test_a_faithful_text_passes() -> None:
    text = (
        "On 10 October 2026 at 03:00 Melito got 165.7 mm in 35 h, 4.73 mm/h on average: "
        "+0.73 decades above T5, which asks 30.9 mm. The drizzle after it, 2.5 mm, "
        "was -0.65. T5 is fitted on 1,425 landslides; 5 % sit below it."
    )
    assert faults(text) == []


def test_fewer_decimals_and_round_numbers_are_fine() -> None:
    assert faults("about 166 mm in 35 hours, against 31 mm; 1,400 landslides") == []


def test_a_total_written_as_an_intensity_is_a_unit_fault() -> None:
    got = check_text("the threshold asks 30.9 mm/h", FACTS, rules=RAIN)
    assert got == [Misquote("30.9 mm/h", "unit", "mm/h", "strongest.needed_mm", 30.9)]
    assert str(got[0]) == "«30.9 mm/h»: unit, strongest.needed_mm is 30.9"


def test_invented_and_badly_rounded_numbers() -> None:
    assert faults("about 0.8 decades above, 172 mm in total") == [
        ("0.8 decades", "rounded"),
        ("172 mm", "invented"),
    ]
    assert faults("only 20 mm") == [("20 mm", "invented")]
    # A unit with no fact near it is invented, even if a unitless fact is close.
    assert faults("9 hours missing") == [("9 hours", "invented")]
    assert str(check_text("only 20 mm", FACTS)[0]) == "«20 mm»: no fact has this number"


def test_numbers_of_the_question_are_not_checked() -> None:
    assert faults("over 48 hours it is fine", question="what about 48 hours?") == []


def test_italian() -> None:
    assert faults("165,7 mm in 35 ore; 1.425 frane; 0,73 decadi", lang="it") == []
    assert faults("165,7 mm/h", lang="it") == [("165,7 mm/h", "unit")]


@pytest.mark.parametrize("unit", ["mm", "millimetres", "MM"])
def test_unit_spellings(unit: str) -> None:
    assert faults(f"165.7 {unit}") == []


# egms-client: shares, signs, strings.
EGMS = {
    "answer": "velocity",
    "measured": True,
    "lon": 14.62,
    "lat": 40.81,
    "velocity_mm_per_year": -4.04,
    "release": "2018-2022",
    "tile": "E47N19",
    "reliability": {"coverage": 0.762, "radius_m": 500, "score": 0.81},
    "regional": {"median_mm_per_year": -1.2, "radius_m": 1000},
    "window": {"first": "2018-01-01", "last": "2022-12-31", "exact": True},
}
GROUND = RULES.with_directions(
    down={"en": [r"sinks?"], "it": [r"sprofonda"]}, up={"en": [r"heaves?"]}
)


def test_numbers_in_english_and_italian() -> None:
    (n,) = numbers("it moves 1,234.5 mm")
    assert (n.value, n.decimals, n.unit, n.sign) == (1234.5, 1, "mm", 0)
    (n,) = numbers("si muove di 1.234,5 mm", "it")
    assert n.value == 1234.5
    assert [n.value for n in numbers("tile E47N19, level L3, the 3rd")] == [3.0]
    assert [n.text for n in numbers("\u22124.0 and +2 and 76 %")] == ["\u22124.0", "+2", "76 %"]
    assert numbers("on 2026-10-10 at 03:00, 12/10, in 2026") == []
    assert numbers("x-4 a/5")[0].sign == 0


def test_figures_keep_signs_and_read_strings() -> None:
    got = list(
        figures({"a_mm": -4.0, "b": "release 2018-2022", "c": [1, None, True], "d": float("nan")})
    )
    assert got == [
        Figure("a_mm", -4.0, "mm"),
        Figure("b", 2018.0, None),
        Figure("b", 2022.0, None),
        Figure("c.0", 1.0, None),
    ]
    assert [f.key for f in figures({"b": "x 1"}, rules=Rules(strings=False))] == []


def test_check_text_rounds_and_reads_shares() -> None:
    assert check_text("it sinks 4 mm/year, 4.0, 4.04; 76% have a value", EGMS) == []
    assert [m.said for m in check_text("it sinks 4.1 and 77%", EGMS)] == ["4.1", "77%"]
    assert check_text("release 2018-2022, tile E47N19", EGMS) == []


def test_directions_and_signs() -> None:
    text = "The cell sinks by 4.0 mm/year; the median drops 1.2. It heaves 4.04."
    assert directions(text, rules=GROUND) == [-1, -1, 1]
    flipped = check_signs(text, EGMS, rules=GROUND)
    assert [(m.fault, m.key, m.fact) for m in flipped] == [("sign", "velocity_mm_per_year", -4.04)]
    assert "other sign" in str(flipped[0])
    assert check_signs("+4.0 and 76% and 500", EGMS)[0].said == "+4.0"
    assert check_signs("si sprofonda di 4,0 mm", EGMS, lang="it", rules=GROUND) == []
    assert check_signs("cresce di 4,0 mm/anno", EGMS, lang="it") != []
    assert directions("goes up 3", rules=Rules()) == [0]


def test_at() -> None:
    assert at(EGMS, "reliability.coverage") == 0.762
    assert at({"cells": [{"v": 1}]}, "cells.0.v") == 1
    assert at(EGMS, "nothing.here") is None
    assert at({"cells": []}, "cells.0") is None


SENTENCES = (
    Sentence(
        "At {lon|five}° E the {component} velocity is {velocity_mm_per_year|signed} mm/year; "
        "{reliability.coverage|pct} of the cells within {reliability.radius_m|int} m have one.",
        "A {lon|five}° E la velocità {component} è {velocity_mm_per_year|signed} mm/anno; "
        "ne ha una il {reliability.coverage|pct} delle celle entro {reliability.radius_m|int} m.",
        lambda f: f.get("measured") is True,
    ),
    Sentence(
        "Score {reliability.score|two}, median {regional.median_mm_per_year|one}.",
        "Punteggio {reliability.score|two}, mediana {regional.median_mm_per_year|one}.",
    ),
    Sentence(
        "Not measured, which is not zero.",
        "Non misurato, che non vuol dire fermo.",
        lambda f: f.get("measured") is False,
    ),
    Sentence(
        "From {window.first|date} to {window.last|date}.",
        "Dal {window.first|date} al {window.last|date}.",
    ),
)


@pytest.mark.parametrize("lang", ["en", "it"])
def test_fill_quotes_only_the_facts_and_reads_back_clean(lang: Any) -> None:
    text = fill(SENTENCES, EGMS, lang, words={"component": "vertical"})
    assert "-4.0" in text or "-4,0" in text
    assert "Not measured" not in text
    assert check_text(text, EGMS, lang=lang) == []
    assert check_claims(text, EGMS, SENTENCES, lang=lang) == []


def test_fill_writes_zero_without_a_sign_and_italian_thousands() -> None:
    facts = EGMS | {
        "velocity_mm_per_year": 0.01,
        "reliability": {"coverage": 0.5, "radius_m": 1500, "score": 0.81},
    }
    text = fill(SENTENCES[:1], facts, "it", words={"component": "verticale"})
    assert "è 0,0 mm/anno" in text and "entro 1.500 m" in text and "50 %" in text


def test_check_claims_finds_a_swap_and_a_flipped_sign() -> None:
    text = fill(SENTENCES, EGMS, words={"component": "vertical"})
    swapped = text.replace("Score 0.81", "Score 0.76").replace("-4.0 mm/year", "+4.0 mm/year")
    got = check_claims(swapped, EGMS, SENTENCES)
    assert [(m.fault, m.key) for m in got] == [
        ("swapped", "velocity_mm_per_year"),
        ("swapped", "reliability.score"),
    ]
    dated = text.replace("2022-12-31", "2023-12-31")
    assert [m.key for m in check_claims(dated, EGMS, SENTENCES)] == ["window.last"]
    no_median = EGMS | {"regional": {"median_mm_per_year": None}}
    nulls = check_claims("Score 0.81, median 1.0.", no_median, SENTENCES)
    assert [m.key for m in nulls] == ["regional.median_mm_per_year"]


def test_fill_refuses_a_template_that_invents() -> None:
    bad = (Sentence("It is 42 mm.", "È 42 mm."),)
    with pytest.raises(ValueError, match="not in the facts"):
        fill(bad, EGMS)


def test_rules_compose() -> None:
    rules = (
        Rules()
        .with_units({"pt": "pt"}, keys=[("_pt", "pt")])
        .with_directions(down={"en": ["sags"]})
    )
    assert rules.unit_of_key("score_pt") == "pt"
    assert rules.unit_of_key("score") is None
    assert directions("it sags 3", rules=rules) == [-1]
    assert numbers("3 pt", rules=Rules())[0].unit is None


def test_a_unit_touching_the_number_is_read() -> None:
    (n,) = numbers("4.73mm/h")
    assert (n.value, n.unit) == (4.73, "mm/h")
    assert [m.fault for m in check_text("42mm", {})] == ["invented"]
    assert numbers("3 mesi")[0].unit is None
    assert numbers("tile E47N19, 42mmx") == []


def test_signs_only_against_facts_of_the_unit_written() -> None:
    facts = {"velocity_mm_per_year": 4, "displacement_mm": -4}
    (wrong,) = check_signs("drops by 4 mm/year", facts)
    assert (wrong.fault, wrong.key) == ("sign", "velocity_mm_per_year")
    assert check_signs("drops by 4 mm", facts) == []
