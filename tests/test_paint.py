import re

import pytest

from merrow import paint

NAVY = ["#081350", "#0E1F6E", "#1259C9"]
GREEN = ["#0D7F57", "#1FB87A"]


def _entry(**over):
    entry = {
        "ink": "#FFFFFF",
        "fills": {"navy": {"stops": NAVY, "angle": 90}},
        "classes": {"xform": {"fill": "navy", "glow": True}},
        "glow": {"std_deviation": 6, "colour": "#2EA4F6", "opacity": 0.6},
    }
    return entry | over


def _paint(entry, classes=("xform", "ingest")):
    return paint.from_entry(entry, lambda text: text, classes)


def test_defs_hold_each_gradient_with_its_stops_and_the_glow_under_the_root():
    defs = _paint(_entry()).defs("d-home-dark")
    assert re.findall(r'id="([^"]+)"', defs) == [
        "d-home-dark-fill-navy",
        "d-home-dark-glow",
    ]
    assert re.findall(r'stop-color="([^"]+)"', defs) == NAVY
    assert 'stdDeviation="6"' in defs
    assert 'x1="0.5" y1="0" x2="0.5" y2="1"' in defs, "90 degrees runs top to bottom"


def test_no_glow_filter_without_a_glowing_class():
    entry = _entry(classes={"xform": {"fill": "navy"}})
    assert "<filter" not in _paint(entry).defs("d")


@pytest.mark.parametrize(
    ("fill", "ink", "worst"),
    [
        (NAVY, "#FFFFFF", None),
        (GREEN, "#FFFFFF", "2.56"),
        (GREEN, "#081350", "3.44"),
        (["#2EA4F6", "#1259C9"], "#FFFFFF", "2.71"),
    ],
    ids=["white-on-navy", "white-on-green", "navy-on-green", "white-on-site-hub"],
)
def test_text_is_checked_on_every_part_of_its_fill(fill, ink, worst):
    entry = _entry(ink=ink, fills={"navy": {"stops": fill}})
    found = _paint(entry).problems()
    if worst is None:
        assert found == []
    else:
        [problem] = found
        assert f"is {worst}:1, under 4.5:1" in problem


@pytest.mark.parametrize(
    ("over", "said"),
    [
        ({"ink": "white"}, "paint.ink: 'white' is not an opaque #RRGGBB colour"),
        ({"ink": "#FFFFFF80"}, "not an opaque"),
        ({"fills": {"navy": {"stops": []}}}, "paint.fills.navy: no stops"),
        ({"fills": {"navy": {"stops": NAVY, "angle": "steep"}}}, "is not a number"),
        (
            {"fills": {"navy": {"stops": NAVY, "angle": "inf"}}},
            "is not a finite number",
        ),
        ({"classes": {"nope": {"fill": "navy"}}}, "the profile has no class nope"),
        ({"classes": {"xform": {"fill": "teal"}}}, "no fill 'teal'"),
        ({"glow": None}, "a class glows but paint.glow is not set"),
        ({"pairs": {"arrow label": ["#FFFFFF"]}}, "paint.pairs.arrow label: a text"),
        ({"logo": {"size": 20, "place": "below"}}, "'below' is not left or above"),
    ],
    ids=[
        "named-colour",
        "alpha",
        "no-stops",
        "angle-word",
        "angle-inf",
        "unknown-class",
        "unknown-fill",
        "glow-unset",
        "pair-of-one",
        "logo-below",
    ],
)
def test_a_wrong_paint_entry_is_refused(over, said):
    with pytest.raises(paint.PaintError, match=re.escape(said)):
        _paint(_entry(**over))


@pytest.mark.parametrize(
    ("pair", "worst"),
    [
        (["#E6F3FF", "#0E1F6E"], None),
        (["#2EA4F6", "#000647"], None),
        (["#64748B", "#000647"], "3.95"),
    ],
    ids=["arrow-label-on-its-pill", "blue-on-the-page", "slate-on-the-page"],
)
def test_other_text_is_checked_on_what_it_sits_on(pair, worst):
    found = _paint(_entry(pairs={"group title": pair})).problems()
    if worst is None:
        assert found == []
    else:
        assert found == [
            f"group title: text {pair[0]} on {pair[1]} is {worst}:1, under 4.5:1"
        ]


def test_aliases_resolve_before_the_checks():
    scope = {"{c.ink}": "#ffffff", "{c.a}": "#081350", "{c.b}": "#1259c9"}
    entry = _entry(ink="{c.ink}", fills={"navy": {"stops": ["{c.a}", "{c.b}"]}})
    painted = paint.from_entry(entry, lambda text: scope.get(text, text), ("xform",))
    assert painted.ink == "#FFFFFF"
    assert painted.fills["navy"].stops == ("#081350", "#1259C9")
