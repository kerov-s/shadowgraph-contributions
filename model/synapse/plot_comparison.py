"""Render the charts from the scored responses published with the benchmark."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter


LABELS = {"company": "Работодатель", "income": "Доход", "role": "Должность", "date": "Дата",
          "source": "Источник", "missing": "Факт отсутствует", "partial": "Неполная выборка",
          "status": "Статус проверки"}
INK, MUTED, PAPER, GRID = "#f0eff7", "#adb3cb", "#171924", "#363b51"
PALETTE = ("#969eb8", "#b9a3ff", "#78ded0")


def new_chart(title, subtitle, size):
    fig, ax = plt.subplots(figsize=size, dpi=160, facecolor=PAPER)
    fig.subplots_adjust(top=.72, bottom=.18, left=.27, right=.91)
    ax.set_facecolor(PAPER)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED, length=0, pad=7)
    for spine in ax.spines.values():
        spine.set_visible(False)
    fig.text(.045, .91, title, color=INK, fontsize=20, fontweight="bold")
    fig.text(.045, .84, subtitle, color=MUTED, fontsize=10.5)
    return fig, ax


def overall(data, output):
    models, total = data["models"], data["cases"]
    fig, ax = new_chart("Как модели отвечают по доске", f"Число вопросов на модель — {total}. Ответы без инструментов доски.", (9, 4.3))
    for i, (model, color) in enumerate(zip(models, PALETTE)):
        correct = sum(row["pass_"] is True for row in model["answers"])
        ax.barh(i, correct / total, height=.51, color=color)
        ax.text(correct / total + .018, i, f"{correct}/{total}", color=INK, va="center", fontsize=11)
    ax.text(.02, 3, "Ожидает обучения", color=MUTED, va="center", fontsize=11)
    ax.set(yticks=range(4), yticklabels=[model["label"] for model in models] + ["Синапс 120B"], ylim=(3.6, -.65),
           xlim=(0, 1.12), xticks=[0, .25, .5, .75, 1])
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.grid(axis="x", color=GRID)
    fig.text(.045, .055, "Синапс small — 100,7 млн параметров. Qwen3.5 — 9 млрд. У 120B пока нет результата.", color=MUTED, fontsize=9)
    fig.savefig(output, facecolor=PAPER)
    plt.close(fig)


def per_task(data, output):
    models = data["models"]
    subtitle = "В каждой строке — доля верных ответов на одну и ту же задачу."
    fig, ax = new_chart("Результаты по типам вопросов", subtitle, (9, 6.8))
    fig.subplots_adjust(top=.77, bottom=.16)
    for j, task in enumerate(LABELS):
        for i, (model, color) in enumerate(zip(models, PALETTE)):
            rows = [row for row in model["answers"] if row["task"] == task]
            correct = sum(row["pass_"] is True for row in rows)
            width = correct / len(rows)
            y = j + (i - 1) * .25
            ax.barh(y, width, height=.19, color=color)
            ax.text(width + .015, y, f"{correct}/{len(rows)}", va="center", color=color, fontsize=8)
    ax.set(yticks=range(len(LABELS)), yticklabels=LABELS.values(), ylim=(len(LABELS) - .5, -.5),
           xlim=(0, 1.11), xticks=[0, .25, .5, .75, 1])
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.grid(axis="x", color=GRID)
    from matplotlib.patches import Patch
    legend = [Patch(color=color, label=model["label"]) for color, model in zip(PALETTE, models)]
    fig.legend(handles=legend, ncols=3, loc="lower left", bbox_to_anchor=(.04, .034),
               labelcolor=INK, frameon=False, fontsize=9)
    fig.savefig(output, facecolor=PAPER)
    plt.close(fig)


def learning_curve(data, output):
    points = data["training"]["validationLoss"]
    fig, ax = new_chart("Ошибка на контрольной выборке", "Синапс small · четыре фиксированных примера", (9, 4.5))
    steps = [row["step"] for row in points]
    scores = [row["loss"] for row in points]
    ax.plot(steps, scores, lw=2.5, marker="o", markersize=5, color=PALETTE[1])
    for i in (0, len(steps) - 1):
        ax.annotate(f"{scores[i]:.2f}".replace(".", ","), (steps[i], scores[i]),
                    xytext=(0, 9), textcoords="offset points", ha="center", color=INK, fontsize=11)
    ax.set(xlabel="Дополнительные шаги обучения", ylabel="Контрольная ошибка (loss)")
    ax.xaxis.label.set_color(MUTED)
    ax.yaxis.label.set_color(MUTED)
    ax.grid(axis="y", color=GRID)
    fig.subplots_adjust(left=.16, bottom=.22)
    fig.savefig(output, facecolor=PAPER)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.results.read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=True)
    overall(data, args.output / "comparison.png")
    per_task(data, args.output / "tasks.png")
    learning_curve(data, args.output / "training.png")
