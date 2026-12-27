"""Three slides, 1920 x 1080, drawn from ``summary.json``. Labels are Vietnamese.

Each method keeps one colour, and also differs by dash, marker or a direct label.
"""
import json
from pathlib import Path
from typing import Any

from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MultipleLocator

from research.fsrs.ev01.settings import StudyError, Workspace

INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
# method: label, colour, dash, marker
STYLE: dict[str, tuple[str, str, Any, str]] = {
    "AVG": ("Đoán trung bình", MUTED, "-", "D"),
    "SM2": ("SM-2 (đã quy đổi)", "#f47230", (0, (6, 2)), "s"),
    "FSRS-D": ("FSRS mặc định", "#257de0", "-", "o"),
    "FSRS-O": ("FSRS tối ưu riêng", "#00b894", (0, (1, 1.4)), "^"),
}
# A title states what the picture shows, so these were written after the results.
TITLES = {
    "calibration": "Gộp chung 50 người, FSRS dự đoán sát thực tế hơn SM-2",
    "logloss": "FSRS mặc định sai ít hơn SM-2, tối ưu riêng còn ít hơn nữa",
    "reviews": "Chỉ học từ những lượt ôn đầu, tham số riêng chưa tốt hơn",
}
FIXTURE_TITLE = "DỮ LIỆU GIẢ LẬP, chỉ để thử chương trình"


def draw_all(place: Workspace) -> None:
    if not place.summary.exists():
        raise StudyError("no results yet: run report first")
    summary = json.loads(place.summary.read_text(encoding="utf-8"))
    titles = dict.fromkeys(TITLES, FIXTURE_TITLE) if place.fixture else TITLES
    draw_calibration(summary, place.out / "calibration.png", titles["calibration"])
    draw_log_loss(summary, place.out / "logloss.png", titles["logloss"])
    extra = place.out / "supplement.json"
    supplement = json.loads(extra.read_text(encoding="utf-8"))["levels"] if extra.exists() else []
    draw_reviews_needed(summary, supplement, place.out / "reviews-needed.png", titles["reviews"])


def draw_calibration(summary: dict[str, Any], path: Path, title: str) -> None:
    curve = summary["calibrationCurve"]
    users = summary["methods"]["SM2"]["logLoss"]["users"]
    figure, axes = _slide(title, f"Lượt ôn kiểm tra của {users} người dùng Anki, mỗi người có trọng số bằng nhau. "
                                 "Càng sát đường chéo càng tốt.")
    points = [value for rows in curve.values() for row in rows for value in (row["predicted"], row["observed"])]
    low = max(0.0, int(min(points) * 10) / 10)
    axes.plot([low, 1], [low, 1], color=MUTED, linewidth=2, linestyle=(0, (6, 4)), label="Dự đoán hoàn hảo", zorder=2)
    for name, rows in curve.items():
        label, colour, dash, marker = STYLE[name]
        axes.plot([row["predicted"] for row in rows], [row["observed"] for row in rows], label=label, color=colour,
                  linestyle=dash, linewidth=3, marker=marker, markersize=12, markeredgecolor="white",
                  markeredgewidth=1.5, zorder=3, clip_on=False)
    axes.set_xlim(low, 1.02)
    axes.set_ylim(low, 1.02)
    for axis in (axes.xaxis, axes.yaxis):
        axis.set_major_formatter(FuncFormatter(lambda value, _: f"{value * 100:.0f}%"))
    axes.set_xlabel("Phương pháp dự đoán khả năng nhớ", fontsize=17, color=INK, labelpad=10)
    axes.set_ylabel("Tỷ lệ nhớ thực tế", fontsize=17, color=INK, labelpad=12)
    axes.grid(color=GRID, linewidth=1)
    axes.legend(fontsize=17, facecolor="white", edgecolor="white", framealpha=1, labelcolor=INK,
                loc="upper left", handlelength=4)
    sm2, fsrs = (summary["methods"][name]["calibrationError"]["mean"] * 100 for name in ("SM2", "FSRS-D"))
    _note(figure, "Tính riêng từng người rồi lấy trung bình, dự đoán lệch thực tế "
                  f"{_number(sm2, '.1f')} điểm % với SM-2, {_number(fsrs, '.1f')} với FSRS mặc định.")
    figure.savefig(path)


def draw_log_loss(summary: dict[str, Any], path: Path, title: str) -> None:
    results = {name: summary["methods"][name]["logLoss"] for name in STYLE}
    figure, axes = _slide(title, f"Log loss trung bình của {results['AVG']['users']} người, càng thấp càng tốt. "
                                 "Vạch đứng là khoảng tin cậy 95% của từng phương pháp.")
    for index, (name, result) in enumerate(results.items()):
        _, colour, _, marker = STYLE[name]
        _interval(axes, index, result["mean"], result["ci95"], colour, marker)
        axes.annotate(_number(result["mean"], ".3f"), (index, result["mean"]), xytext=(20, 0),
                      textcoords="offset points", fontsize=22, weight="bold", color=INK, va="center",
                      bbox={"facecolor": "white", "edgecolor": "none", "pad": 2})
    axes.set_xlim(-0.5, len(results) - 0.35)
    axes.set_xticks(range(len(results)), [STYLE[name][0] for name in results])
    low, high = min(row["ci95"][0] for row in results.values()), max(row["ci95"][1] for row in results.values())
    axes.set_ylim(low - 0.12 * (high - low), high + 0.12 * (high - low))
    axes.yaxis.set_major_formatter(FuncFormatter(lambda value, _: _number(value, ".2f")))
    axes.set_ylabel("Log loss (trục không bắt đầu từ 0)", fontsize=17, color=INK, labelpad=12)
    axes.grid(axis="y", color=GRID, linewidth=1)
    axes.tick_params(axis="x", labelsize=18, labelcolor=INK)
    default, personal = summary["comparisons"][:2]
    _note(figure, "Các vạch chồng nhau vì người dùng rất khác nhau, nên phải so trên từng người (số âm là tốt hơn):\n"
                  f"FSRS mặc định − SM-2 = {_change(default)}.  FSRS tối ưu − mặc định = {_change(personal)}.")
    figure.savefig(path)


def draw_reviews_needed(
    summary: dict[str, Any], supplement: list[dict[str, Any]], path: Path, title: str,
) -> None:
    rows = summary["reviewsNeeded"]["levels"]
    figure, axes = _slide(title, "Mức giảm log loss khi thay tham số mặc định bằng tham số riêng. "
                                 "Trên 0 là có lợi. Vạch đứng là khoảng tin cậy 95%.")
    axes.axhline(0, color=MUTED, linewidth=2, linestyle=(0, (6, 4)), zorder=2)
    _, colour, _, marker = STYLE["FSRS-O"]
    lam = _number(summary["lam"], ".2g")
    # No line between the points: each level has its own group of users.
    series = [(rows, -0.14, colour, marker, f"λ = {lam}, chọn khi học từ toàn bộ lịch sử (theo kế hoạch)")]
    if supplement:
        series.append((supplement, 0.14, "#6a4ce2", "o", "λ chọn riêng cho từng mức (phân tích bổ sung)"))
    for levels, shift, series_colour, series_marker, label in series:
        for index, row in enumerate(levels):
            _interval(axes, index + shift, -row["mean"], [-row["ci95"][1], -row["ci95"][0]], series_colour,
                      series_marker, label if index == 0 else None)
            axes.annotate(_number(-row["mean"], "+.3f"), (index + shift, -row["mean"]), xytext=(14 if shift > 0 else -14, 0),
                          textcoords="offset points", fontsize=17, weight="bold", color=INK, va="center",
                          ha="left" if shift > 0 else "right",
                          bbox={"facecolor": "white", "edgecolor": "none", "pad": 2}, zorder=5)
    axes.set_xlim(-0.6, len(rows) - 0.4)
    axes.set_xticks(range(len(rows)), [
        f"{row['reviews']:,}".replace(",", ".") + f" lượt\n{row['users']} người" for row in rows
    ])
    ends = [0.0] + [-value for row in [*rows, *supplement] for value in row["ci95"]]
    margin = 0.12 * (max(ends) - min(ends))
    axes.set_ylim(min(ends) - margin, max(ends) + margin)
    axes.annotate("0 = bằng tham số mặc định", (0, 0), xycoords=("axes fraction", "data"), xytext=(0, 8),
                  textcoords="offset points", fontsize=16, color=MUTED, ha="left", va="bottom")
    axes.yaxis.set_major_locator(MultipleLocator(0.05))
    axes.legend(fontsize=16, facecolor="white", edgecolor="white", framealpha=1, labelcolor=INK,
                loc="lower right", handlelength=1)
    axes.yaxis.set_major_formatter(FuncFormatter(lambda value, _: _number(value, ".2f") if value else "0"))
    axes.set_xlabel("Số lượt ôn được chấm dùng để tối ưu", fontsize=17, color=INK, labelpad=10)
    axes.set_ylabel("Log loss giảm được", fontsize=17, color=INK, labelpad=12)
    axes.grid(axis="y", color=GRID, linewidth=1)
    axes.tick_params(axis="x", labelsize=18, labelcolor=INK)
    figure.savefig(path)


def _slide(title: str, subtitle: str) -> tuple[Figure, Axes]:
    figure = Figure(figsize=(12.8, 7.2), dpi=150, facecolor="white")
    FigureCanvasAgg(figure)
    axes = figure.add_axes((0.105, 0.19, 0.865, 0.61))
    axes.tick_params(labelsize=16, colors=MUTED, length=0, pad=8)
    axes.set_axisbelow(True)
    for side in axes.spines.values():
        side.set_visible(False)
    figure.text(0.02, 0.92, title, fontsize=24, weight="bold", color=INK)
    figure.text(0.02, 0.86, subtitle, fontsize=15, color=MUTED)
    return figure, axes


def _note(figure: Figure, text: str) -> None:
    figure.text(0.02, 0.025, text, fontsize=13.5, color=MUTED, linespacing=1.4)


def _change(row: dict[str, Any]) -> str:
    low, high = row["ci95"]
    return f"{_number(row['mean'], '+.3f')} [{_number(low, '+.3f')}; {_number(high, '+.3f')}]"


def _interval(
    axes: Axes, x: float, mean: float, ends: list[float], colour: str, marker: str, label: str | None = None,
) -> None:
    axes.plot([x, x], ends, color=colour, linewidth=5, solid_capstyle="round", zorder=3)
    axes.plot([x], [mean], color=colour, marker=marker, markersize=17, markeredgecolor="white",
              markeredgewidth=2, zorder=4, linestyle="none", label=label)


def _number(value: float, spec: str) -> str:
    return format(value, spec).replace(".", ",").replace("-", "−")
