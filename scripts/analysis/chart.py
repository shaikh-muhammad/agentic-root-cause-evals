"""The chart of the report and the three cards of README.md, as SVG files.

Blue is plain and orange has stripes, and every bar has its number, so nothing
depends on color. The background is white in every theme.
"""

from html import escape

INK, QUIET, LINE, PAPER = "#191919", "#666666", "#c2c2c2", "#ffffff"
SERIES = {"without_runbook": "#257de0", "with_runbook": "#f47230"}
STRIPE = "#b84a12"
FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"
WIDTH, LEFT, RIGHT, BAR, GAP, ROW = 760, 250, 50, 14, 2, 44


def draw(title: str, about: str, names: dict[str, str], groups: list[tuple]) -> str:
    """A group is a heading and its rows. A row is a label and one count per series."""
    most = max(n for _, rows in groups for _, counts in rows for n in counts.values())
    scale = (WIDTH - LEFT - RIGHT) / most
    parts, y = [], 96
    for heading, rows in groups:
        parts.append(_text(24, y, heading, size=13, weight=600, fill=QUIET))
        y += 12
        top = y
        for label, counts in rows:
            middle = y + ROW / 2
            parts.append(_text(LEFT - 12, middle + 5, label, anchor="end"))
            bar = middle - BAR - GAP / 2
            for name in SERIES:
                length = counts[name] * scale
                if length:
                    parts.append(_bar(bar, length, _fill(name)))
                number = str(counts[name])
                parts.append(_text(LEFT + length + 7, bar + 11.5, number, size=13))
                bar += BAR + GAP
            y += ROW
        parts.append(f'<path d="M{LEFT} {top}V{y}" stroke="{LINE}"/>')
        y += 30
    height = y - 8
    legend, x = [], 24
    for name in SERIES:
        square = f'<rect x="{x}" y="52" width="14" height="14" fill="{_fill(name)}"/>'
        legend += [square, _text(x + 21, 64, names[name], size=13)]
        x += 250
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" '
            f'width="{WIDTH}" height="{height}" role="img" aria-labelledby="t d" '
            f'font-family="{FONT}">',
            f'<title id="t">{escape(title)}</title>',
            f'<desc id="d">{escape(about)}</desc>',
            '<defs><pattern id="stripes" width="6" height="6" '
            'patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            f'<rect width="6" height="6" fill="{SERIES["with_runbook"]}"/>'
            f'<rect width="2" height="6" fill="{STRIPE}"/></pattern></defs>',
            f'<rect width="{WIDTH}" height="{height}" fill="{PAPER}"/>',
            _text(24, 32, title, size=17, weight=600),
            *legend,
            *parts,
            "</svg>\n",
        ]
    )


CARD, SPACE, CARD_HEIGHT = 304, 24, 260
CARD_COLORS = {"fixed_rules": "#5b6470", **SERIES}
TINTS = {
    "fixed_rules": "#f3f4f6",
    "without_runbook": "#eaf3fd",
    "with_runbook": "#fef1ea",
}


def cards(made: list[dict], about: str) -> str:
    """One card for each way to handle the cases: how many were right, and the harm."""
    width = len(made) * (CARD + SPACE) - SPACE
    parts = []
    for number, card in enumerate(made):
        x, color = number * (CARD + SPACE), CARD_COLORS[card["key"]]
        inner = CARD - 48
        share = inner * card["right"] / card["of"]
        parts += [
            f'<rect x="{x + 1}" y="1" width="{CARD - 2}" height="{CARD_HEIGHT - 2}" '
            f'rx="14" fill="{TINTS[card["key"]]}" stroke="{color}" stroke-width="2"/>',
            _text(x + 24, 38, card["name"], size=19, weight=600),
            f'<text x="{x + 24}" y="106" fill="{INK}"><tspan font-size="58" '
            f'font-weight="700">{card["right"]}</tspan><tspan font-size="20" dx="8">'
            f"of {card['of']} right</tspan></text>",
            f'<rect x="{x + 24}" y="126" width="{inner}" height="10" rx="5" '
            f'fill="{PAPER}"/>',
            f'<rect x="{x + 24}" y="126" width="{share:.1f}" '
            f'height="10" rx="5" fill="{color}"/>',
        ]
        for line, (label, text) in enumerate(card["lines"]):
            y = 168 + 44 * line
            parts.append(_text(x + 24, y, label, size=15, fill="#4a4a4a"))
            parts.append(_text(x + 24, y + 20, text, size=17, weight=600))
    title = "How many of the 40 cases each one got right"
    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="0 0 {width} {CARD_HEIGHT}" '
            f'width="{width}" height="{CARD_HEIGHT}" role="img" aria-labelledby="t d" '
            f'font-family="{FONT}">',
            f'<title id="t">{escape(title)}</title>',
            f'<desc id="d">{escape(about)}</desc>',
            *parts,
            "</svg>\n",
        ]
    )


def _fill(name: str) -> str:
    return "url(#stripes)" if name == "with_runbook" else SERIES[name]


def _bar(y: float, length: float, fill: str) -> str:
    """Square at the start, and round at the end."""
    r = min(4, length)
    return (
        f'<path d="M{LEFT} {y:g}h{length - r:.1f}a{r:g} {r:g} 0 0 1 {r:g} {r:g}'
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
