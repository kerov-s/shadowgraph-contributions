"""Build a local report with the measured comparison and training curves."""

import argparse
import json
from pathlib import Path

from plot_comparison import GRID, INK, MUTED, PAPER, PercentFormatter, new_chart, plt


BASELINE = "#a7afc5"
NEW = "#b9a3ff"
QWEN = "#78ded0"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def tally(rows):
    return sum(row["pass_"] is True for row in rows), len(rows)


def percent_plot(ax):
    ax.set(xlim=(0, 1.12), xticks=[0, .25, .5, .75, 1])
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.grid(axis="x", color=GRID)


def add_bar(ax, position, rows, color, height):
    correct, total = tally(rows)
    ax.barh(position, correct / total, color=color, height=height)
    ax.text(correct / total + .02, position, f"{correct}/{total}", color=INK, va="center")


def comparison(models, output):
    fig, ax = new_chart("Синапс 300M на 24 вопросах",
                        "Отложенные вопросы по доске. Одинаковые задания для всех результатов.", (10, 4.6))
    fig.subplots_adjust(left=.30)
    labels = (
        ("Синапс small", models[0], BASELINE),
        ("Qwen3.5 9B", models[1], QWEN),
        ("Синапс 300M · до", models[2], "#816bab"),
        ("Синапс 300M · после", models[3], NEW),
    )
    for i, (_, rows, color) in enumerate(labels):
        add_bar(ax, i, rows, color, .53)
    ax.set(yticks=range(4), yticklabels=[item[0] for item in labels], ylim=(3.65, -.65))
    percent_plot(ax)
    fig.text(.045, .055, "Small и Qwen генерируют текст. Синапс 300M выбирает тип вопроса и читает данные графа.",
             color=MUTED, fontsize=9)
    fig.savefig(output, facecolor=PAPER)
    plt.close(fig)


def training_curve(phases, chosen_step, output):
    from matplotlib.ticker import MaxNLocator

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.6), dpi=160, facecolor=PAPER)
    fig.subplots_adjust(top=.72, left=.08, right=.97, bottom=.19, wspace=.22)
    fig.text(.045, .91, "Обучение Синапса 300M", color=INK, fontsize=20, fontweight="bold")
    fig.text(.045, .84, "26 контрольных формулировок · собственные веса Синапса", color=MUTED, fontsize=10.5)
    extractor = (lambda row: row["correct"] / row["total"], lambda row: row["loss"])
    for ax, value, title in zip(axes, extractor, ("Верно определённые типы вопросов", "Ошибка классификации")):
        ax.set_facecolor(PAPER)
        ax.set_title(title, color=INK, loc="left", fontsize=10, pad=12)
        ax.tick_params(colors=MUTED, length=0, pad=7)
        ax.xaxis.set_major_locator(MaxNLocator(6, integer=True))
        ax.set_xlabel("Выполненные шаги обучения", color=MUTED)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.grid(axis="y", color=GRID)
        ax.set_axisbelow(True)
        for phase, color in zip(phases, (NEW, "#e4b477", "#85baf1")):
            points = phase["history"]
            steps = [phase["offset"] + row["step"] for row in points]
            ax.plot(steps, [value(row) for row in points], color=color, marker="o", lw=2.2, markersize=4)
        for phase in phases[1:]:
            ax.axvline(phase["offset"], color=MUTED, alpha=.25)
        ax.axvline(chosen_step, color=QWEN, ls="--", alpha=.65)
    axes[0].set_ylim(0, 1.06)
    axes[0].yaxis.set_major_formatter(PercentFormatter(1))
    fig.text(.045, .048, f"Цвета показывают этапы обучения. Пунктир отмечает выбранную контрольную точку на шаге {chosen_step}.",
             color=MUTED, fontsize=9)
    fig.savefig(output, facecolor=PAPER)
    plt.close(fig)


def graph_tests(before, after, output):
    fig, ax = new_chart("Проверка на новых досках",
                        "Число верных ответов до и после обучения выбору данных.", (10, 4.2))
    fig.subplots_adjust(left=.30)
    for i, name in enumerate(("standard", "mixed")):
        add_bar(ax, i - .14, before[name], BASELINE, .22)
        add_bar(ax, i + .14, after[name], NEW, .22)
    ax.set(yticks=[0, 1], yticklabels=["64 отложенных вопроса", "28 вопросов с несколькими людьми"], ylim=(1.5, -.5))
    percent_plot(ax)
    from matplotlib.patches import Patch
    fig.legend(handles=[Patch(color=BASELINE, label="До обучения"), Patch(color=NEW, label="После обучения")],
               ncols=2, loc="lower left", bbox_to_anchor=(.04, .025), labelcolor=INK, frameon=False, fontsize=9)
    fig.savefig(output, facecolor=PAPER)
    plt.close(fig)


def main(args):
    training = read(args.training)
    phases = [{**training, "offset": 0}]
    for path in args.additional_training:
        additional = read(path)
        last = phases[-1]
        phases.append({**additional, "offset": last["offset"] + last["history"][-1]["step"]})
    if args.selected_phase >= len(phases):
        raise ValueError("No log for the selected training phase")
    before, after = (read(path) for path in (args.before, args.after))
    reference = read(args.reference)
    small = next(model["answers"] for model in reference["models"] if model["id"] == "small-after")
    qwen = next(model["answers"] for model in reference["models"] if model["id"] == "qwen3.5:9b")
    evidence = [{row["case"]: row for row in state["standard"]} for state in (before, after)]
    aligned = [small, qwen, *[[source[row["case"]] for row in small] for source in evidence]]
    for data in aligned[1:]:
        for expected, observed in zip(small, data, strict=True):
            if any(expected[key] != observed[key] for key in ("case", "task", "question", "expected")):
                raise ValueError("The comparison runs do not use the same questions")
    args.output.mkdir(parents=True, exist_ok=True)
    chosen_step = phases[args.selected_phase]["offset"] + after["step"]
    data = {"training": phases, "selectedStep": chosen_step, "before": before, "after": after,
            "reference": {"small": small, "qwen": qwen}}
    (args.output / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    comparison(aligned, args.output / "comparison.png")
    training_curve(phases, chosen_step, args.output / "training.png")
    graph_tests(before, after, args.output / "boards.png")
    counts = [f"{correct}/{total}" for correct, total in map(tally, aligned)]
    base = phases[0]["history"][0]
    selected = next(row for row in phases[args.selected_phase]["history"] if row["step"] == after["step"])
    steps = sum(phase["history"][-1]["step"] for phase in phases)
    labels = ("Синапс small", "Qwen3.5 9B", "Синапс 300M до обучения", "Синапс 300M после обучения")
    table = "\n".join(f"| {label} | {count} |" for label, count in zip(labels, counts))
    (args.output / "README.md").write_text(
        f"# Синапс 300M\n\n"
        f"Модель содержит 298 694 400 параметров и использует собственные веса Синапса small как основу. "
        f"Обучение на процессоре включило {steps} шагов. Для итогового теста выбрана контрольная точка "
        f"после {chosen_step} выполненных шагов. На 26 отдельных формулировках она распознала "
        f"{selected['correct']} типов вопросов из {selected['total']}. До обучения результат был {base['correct']}/{base['total']}.\n\n"
        f"## Сравнение на 24 вопросах\n\n"
        f"| Модель | Верные ответы |\n| --- | ---: |\n{table}\n\n"
        f"![Сравнение моделей](comparison.png)\n\n"
        f"Small и Qwen3.5 9B генерировали текст в предыдущем прогоне 7.0.70. В этом прогоне Синапс 300M "
        f"определял тип вопроса, а ответ формировался по карточкам, связям и источникам. "
        f"В таблице сравниваются ответы по доске при разных способах обработки вопроса.\n\n"
        f"![Обучение](training.png)\n\n"
        f"Контрольная точка выбиралась по распознаванию формулировок. "
        f"Вопросы для итоговых графиков в обучение не входили.\n\n"
        f"![Проверка на отложенных досках](boards.png)\n\n"
        f"На четырёх дополнительных досках по два человека со своими работодателями, должностями, доходами и источниками. "
        f"Ответы и предсказанные типы каждого вопроса сохранены в [результатах](results.json).\n",
        encoding="utf-8",
    )
    for label, rows in zip(("small", "qwen", "300M before", "300M after"), aligned):
        print(label, tally(rows))
    print("multi-person boards", tally(before["mixed"]), tally(after["mixed"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("training", "before", "after", "reference", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--additional-training", type=Path, action="append", default=[])
    parser.add_argument("--selected-phase", type=int, choices=(0, 1, 2), default=0)
    main(parser.parse_args())
