"""The learning curve for slides. Labels are Vietnamese; every line differs in colour and dash."""
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, NullLocator

INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
# column, label, colour, dash, marker. The order is the legend's order.
# Two lines are constant, so they carry no markers.
LINES = (
    ("loss_unpenalized", "Tối ưu, không có thành phần phạt", "#f47230", (0, (6, 2)), "s"),
    ("loss_default", "Tham số mặc định, không tối ưu", MUTED, (0, (6, 2, 1, 2)), ""),
    ("loss_penalized", "Tối ưu, có thành phần phạt (λ = {lam})", "#257de0", "-", "o"),
    ("loss_truth", "Tham số thật, mức tốt nhất có thể đạt", "#00b894", (0, (1, 1.6)), ""),
)


def draw_learning_curve(rows: Sequence[dict[str, Any]], path: Path, *, lam: float) -> None:
    """Draw one scenario's summary rows, sorted by number of reviews."""
    reviews = [row["reviews"] for row in rows]
    figure = Figure(figsize=(12, 6.75), dpi=160, facecolor="white")
    FigureCanvasAgg(figure)
    axes = figure.add_axes((0.085, 0.13, 0.885, 0.68))
    for column, label, colour, dash, marker in LINES:
        axes.plot(
            reviews, [row[column] for row in rows], label=label.format(lam=_number(lam, "g")), color=colour,
            linestyle=dash, linewidth=3, marker=marker, markersize=10, markeredgecolor="white",
            markeredgewidth=1.5, clip_on=False,
        )
    axes.set_xscale("log")
    axes.set_xticks(reviews, [f"{count:,}".replace(",", ".") for count in reviews])
    axes.xaxis.set_minor_locator(NullLocator())
    axes.yaxis.set_major_formatter(FuncFormatter(lambda value, _: _number(value, ".2f")))
    axes.set_xlabel("Số lượt ôn dùng để học (thang log)", fontsize=16, color=INK, labelpad=8)
    axes.set_ylabel("Log loss trên tập kiểm tra", fontsize=16, color=INK, labelpad=10)
    axes.tick_params(labelsize=15, colors=MUTED, length=0, pad=8)
    axes.grid(axis="y", color=GRID, linewidth=1)
    axes.set_axisbelow(True)
    for side in axes.spines.values():
        side.set_visible(False)
    # An opaque box keeps the grid from running through the text.
    axes.legend(
        fontsize=15, facecolor="white", edgecolor="white", framealpha=1, labelcolor=INK, loc="upper right",
        handlelength=4,
    )
    figure.text(0.02, 0.93, "Sai số dự đoán trí nhớ theo số lượt ôn", fontsize=23, weight="bold", color=INK)
    figure.text(
        0.02, 0.87, f"Dữ liệu giả lập, trung bình {rows[0]['learners']} người học. Càng thấp càng tốt.",
        fontsize=16, color=MUTED,
    )
    figure.savefig(path)


def _number(value: float, spec: str) -> str:
    return format(value, spec).replace(".", ",")
