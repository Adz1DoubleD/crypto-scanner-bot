"""Charts drawn on the server as SVG, so pages need no scripts."""

import html
import math

WIDTH, HEIGHT = 480, 200
LEFT, RIGHT, TOP, BOTTOM = 60, 24, 14, 26


def chart(
    points: list[tuple[str, float]],
    kind: str,
    ends: tuple[str, str] = ("", ""),
) -> str:
    """A line or column chart of (tooltip, value) points, with a zero baseline.

    kind is "line" for a running total or "columns" for one bar per item, blue
    above zero and red below. ends label the start and end of the x axis.
    """
    values = [v for _, v in points]
    lo, hi = min(0.0, *values), max(0.0, *values)
    if lo == hi:
        hi = lo + 1
    raw = (hi - lo) / 4
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw)
    lo, hi = math.floor(lo / step) * step, math.ceil(hi / step) * step
    places = max(0, -math.floor(math.log10(step)))
    plot_w, plot_h = WIDTH - LEFT - RIGHT, HEIGHT - TOP - BOTTOM

    def y(v: float) -> float:
        return TOP + (hi - v) / (hi - lo) * plot_h

    out = [
        f"<svg class='chart' viewBox='0 0 {WIDTH} {HEIGHT}' role='img' "
        f"aria-label='{'Running total' if kind == 'line' else 'Results'} chart'>"
    ]
    tick = lo
    while tick <= hi + step / 2:
        ty = y(tick)
        out.append(
            f"<line class='{'axis' if abs(tick) < step / 2 else 'grid'}' "
            f"x1='{LEFT}' x2='{WIDTH - RIGHT}' y1='{ty:.1f}' y2='{ty:.1f}'/>"
            f"<text x='{LEFT - 8}' y='{ty + 4:.1f}' text-anchor='end'>"
            f"{0 if abs(tick) < step / 2 else tick:+.{places}f}</text>"
        )
        tick += step
    out.append(
        f"<text x='{LEFT}' y='{HEIGHT - 6}'>{html.escape(ends[0])}</text>"
        f"<text x='{WIDTH - RIGHT}' y='{HEIGHT - 6}' text-anchor='end'>"
        f"{html.escape(ends[1])}</text>"
    )

    slot = plot_w / len(points)
    zero = y(0)
    if kind == "columns":
        width = min(24.0, max(1.0, slot * 0.7))
        for i, (tip, v) in enumerate(points):
            x = LEFT + i * slot + (slot - width) / 2
            end = y(v)
            r = min(4.0, width / 2, abs(zero - end))
            corner = end + (r if v >= 0 else -r)
            out.append(
                f"<g><title>{html.escape(tip)}</title>"
                f"<rect class='hit' x='{LEFT + i * slot:.1f}' y='{TOP}' "
                f"width='{slot:.1f}' height='{plot_h}'/>"
                f"<path class='mark' fill='var({'--up' if v >= 0 else '--down'})' "
                f"d='M{x:.1f} {zero:.1f}V{corner:.1f}Q{x:.1f} {end:.1f} "
                f"{x + r:.1f} {end:.1f}H{x + width - r:.1f}Q{x + width:.1f} "
                f"{end:.1f} {x + width:.1f} {corner:.1f}V{zero:.1f}Z'/></g>"
            )
    else:
        coords = [(LEFT + (i + 0.5) * slot, y(v)) for i, (_, v) in enumerate(points)]
        out.append(
            "<polyline fill='none' stroke='var(--up)' stroke-width='2' "
            "stroke-linejoin='round' stroke-linecap='round' points='"
            + " ".join(f"{cx:.1f},{cy:.1f}" for cx, cy in coords)
            + "'/>"
        )
        for (tip, _), (cx, cy) in zip(points, coords, strict=True):
            out.append(
                f"<g class='point'><title>{html.escape(tip)}</title>"
                f"<rect class='hit' x='{cx - slot / 2:.1f}' y='{TOP}' "
                f"width='{slot:.1f}' height='{plot_h}'/>"
                f"<circle class='dot' cx='{cx:.1f}' cy='{cy:.1f}' r='4' "
                "fill='var(--up)' stroke='var(--card)' stroke-width='2'/></g>"
            )
        last_x, last_y = coords[-1]
        out.append(
            f"<circle cx='{last_x:.1f}' cy='{last_y:.1f}' r='4' fill='var(--up)' "
            "stroke='var(--card)' stroke-width='2'/>"
            f"<text x='{last_x + 8:.1f}' y='{last_y + 4:.1f}'>"
            f"{values[-1]:+.{places + 1}f}</text>"
        )
    out.append("</svg>")
    if kind == "columns":
        out.append(
            "<div class='legend'><span><i style='background:var(--up)'></i>Up</span>"
            "<span><i style='background:var(--down)'></i>Down</span></div>"
        )
    return "".join(out)


def bars(rows: list[tuple[str, int]]) -> str:
    """A horizontal bar per (label, count), longest first, with the count at the tip."""
    rows = sorted(rows, key=lambda r: -r[1])
    label_w, row_h, bar_h = 140, 30, 18
    plot_w = WIDTH - label_w - 40
    top = max(c for _, c in rows) or 1
    out = [
        f"<svg class='chart' viewBox='0 0 {WIDTH} {len(rows) * row_h + 4}' "
        "role='img' aria-label='Counts by reason'>"
    ]
    for i, (label, count) in enumerate(rows):
        ty = i * row_h + 4
        w = max(2.0, count / top * plot_w)
        r = min(4.0, w / 2)
        out.append(
            f"<g><title>{html.escape(label)}: {count}</title>"
            f"<rect class='hit' x='0' y='{ty}' width='{WIDTH}' height='{row_h}'/>"
            f"<text x='{label_w - 8}' y='{ty + bar_h - 4}' text-anchor='end'>"
            f"{html.escape(label)}</text>"
            f"<path class='mark' fill='var(--up)' d='M{label_w} {ty}H{label_w + w - r:.1f}"
            f"Q{label_w + w:.1f} {ty} {label_w + w:.1f} {ty + r:.1f}"
            f"V{ty + bar_h - r:.1f}Q{label_w + w:.1f} {ty + bar_h} "
            f"{label_w + w - r:.1f} {ty + bar_h}H{label_w}Z'/>"
            f"<text x='{label_w + w + 6:.1f}' y='{ty + bar_h - 4}'>{count}</text></g>"
        )
    out.append("</svg>")
    return "".join(out)
