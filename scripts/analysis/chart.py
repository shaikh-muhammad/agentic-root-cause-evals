"""The chart of the report and the three cards of README.md, as SVG files.

Every bar has its number, so nothing depends on color. The background is white in every
theme. Each picture has a narrow version too, because text in a wide one is too small to
read on a phone.
"""

from html import escape
from textwrap import wrap

INK, QUIET, LINE, PAPER = "#191919", "#666666", "#c2c2c2", "#ffffff"
BORDER = "#d0d5dc"  # The same as in docs/how-it-works.svg.
SERIES = {"without_runbook": "#257de0", "with_runbook": "#d95a16"}
FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"
WIDTH, LEFT, RIGHT, BAR, GAP, ROW = 760, 250, 50, 14, 2, 44
PHONE = 400


def draw(
    title: str,
    about: str,
    names: dict[str, str],
    groups: list[tuple],
    phone: bool = False,
) -> str:
    """A group is a heading and its rows. A row is a label and one count per series.

    On a phone, the label of a row is above its bars and not beside them.
    """
    width, left = (PHONE, 20) if phone else (WIDTH, LEFT)
    size, above = (15, 24) if phone else (14, 0)
    most = max(n for _, rows in groups for _, counts in rows for n in counts.values())
    scale = (width - left - RIGHT) / most
    parts, y = [], 32
    for line in wrap(title, 40 if phone else 90):
        parts.append(_text(20, y, line, size=17, weight=600))
        y += 23
    x = 20
    for name in SERIES:
        square = f'<rect x="{x}" y="{y - 3}" width="14" height="14" '
        parts.append(f'{square}fill="{SERIES[name]}"/>')
        parts.append(_text(x + 21, y + 9, names[name], size=size))
        x += 130
    y += 41
    for heading, rows in groups:
        parts.append(_text(20, y, heading, size=size, weight=600, fill=QUIET))
        y += 12
        top = y
        for label, counts in rows:
            middle = y + above + ROW / 2
            if phone:
                parts.append(_text(left, middle - BAR - 8, label, size=size))
            else:
                parts.append(_text(left - 12, middle + 5, label, anchor="end"))
            bar = middle - BAR - GAP / 2
            for name in SERIES:
                length = counts[name] * scale
                if length:
                    parts.append(_bar(left, bar, length, SERIES[name]))
                number = str(counts[name])
                parts.append(_text(left + length + 7, bar + 12, number, size=size))
                bar += BAR + GAP
            y += above + ROW
        if not phone:
            parts.append(f'<path d="M{left} {top}V{y}" stroke="{LINE}"/>')
        y += 30
    height = y - 8
    return _svg(
        width,
        height,
        title,
        about,
        [
            f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" '
            f'fill="{PAPER}" stroke="{BORDER}" stroke-width="2"/>',
            *parts,
        ],
    )


CARD, SPACE, CARD_HEIGHT = 304, 24, 260
PHONE_SPACE, PHONE_HEIGHT = 12, 164
CARD_COLORS = {"fixed_rules": "#5b6470", **SERIES}
TINTS = {
    "fixed_rules": "#f3f4f6",
    "without_runbook": "#eaf3fd",
    "with_runbook": "#fef1ea",
}


def cards(made: list[dict], about: str, phone: bool = False) -> str:
    """One card for each way to handle the cases: how many were right, and the harm.

    On a phone, they are below each other.
    """
    title = "How many of the 40 cases each one got right"
    parts = []
    for number, card in enumerate(made):
        if phone:
            parts += _phone_card(number * (PHONE_HEIGHT + PHONE_SPACE), card)
        else:
            parts += _card(number * (CARD + SPACE), card)
    if phone:
        height = len(made) * (PHONE_HEIGHT + PHONE_SPACE) - PHONE_SPACE
        return _svg(PHONE, height, title, about, parts)
    return _svg(len(made) * (CARD + SPACE) - SPACE, CARD_HEIGHT, title, about, parts)


def _card(x: int, card: dict) -> list[str]:
    parts = [
        _panel(x, 0, CARD, CARD_HEIGHT, card),
        _text(x + 24, 38, card["name"], size=19, weight=600),
        _right(x + 24, 106, card, 58, 20),
        *_share(x + 24, 126, CARD - 48, card),
    ]
    for line, (label, text) in enumerate(card["lines"]):
        y = 168 + 44 * line
        parts.append(_text(x + 24, y, label, size=15, fill="#4a4a4a"))
        parts.append(_text(x + 24, y + 20, text, size=17, weight=600))
    return parts


def _phone_card(y: int, card: dict) -> list[str]:
    parts = [
        _panel(0, y, PHONE, PHONE_HEIGHT, card),
        _text(20, y + 30, card["name"], size=18, weight=600),
        _right(20, y + 74, card, 42, 18),
        *_share(20, y + 88, PHONE - 40, card),
    ]
    for line, (label, text) in enumerate(card["lines"]):
        words = f"{label}: {text}"
        parts.append(_text(20, y + 124 + 23 * line, words, size=16))
    return parts


def _panel(x: int, y: int, width: int, height: int, card: dict) -> str:
    return (
        f'<rect x="{x + 1}" y="{y + 1}" width="{width - 2}" height="{height - 2}" '
        f'rx="14" fill="{TINTS[card["key"]]}" stroke="{CARD_COLORS[card["key"]]}" '
        'stroke-width="2"/>'
    )


def _right(x: int, y: int, card: dict, large: int, small: int) -> str:
    return (
        f'<text x="{x}" y="{y}" fill="{INK}"><tspan font-size="{large}" '
        f'font-weight="700">{card["right"]}</tspan><tspan font-size="{small}" dx="8">'
        f"of {card['of']} right</tspan></text>"
    )


def _share(x: int, y: int, width: int, card: dict) -> list[str]:
    """How much of the cases was right, as a bar."""
    place = f'<rect x="{x}" y="{y}" height="10" rx="5"'
    share = width * card["right"] / card["of"]
    return [
        f'{place} width="{width}" fill="{PAPER}"/>',
        f'{place} width="{share:.1f}" fill="{CARD_COLORS[card["key"]]}"/>',
    ]


def _svg(width: int, height: float, title: str, about: str, parts: list[str]) -> str:
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}" role="img" aria-labelledby="t d" '
            f'font-family="{FONT}">',
            f'<title id="t">{escape(title)}</title>',
            f'<desc id="d">{escape(about)}</desc>',
            *parts,
            "</svg>\n",
        ]
    )


def _bar(x: float, y: float, length: float, fill: str) -> str:
    """Square at the start, and round at the end."""
    r = min(4, length)
    return (
        f'<path d="M{x} {y:g}h{length - r:.1f}a{r:g} {r:g} 0 0 1 {r:g} {r:g}'
        f'v{BAR - 2 * r:g}a{r:g} {r:g} 0 0 1 -{r:g} {r:g}h-{length - r:.1f}z" '
        f'fill="{fill}"/>'
    )


def _text(
    x: float,
    y: float,
    text: str,
    *,
    size: int = 14,
    weight: int = 400,
    fill: str = INK,
    anchor: str = "start",
) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:g}" font-size="{size}" font-weight="{weight}" '
        f'fill="{fill}" text-anchor="{anchor}">{escape(text)}</text>'
    )
