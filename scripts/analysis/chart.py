"""The chart of the report: the outcomes without and with the runbook, as an SVG file.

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
        x += 190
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
