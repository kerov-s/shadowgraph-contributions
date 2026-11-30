"""Render measured chat validation and verbatim generations from a CUDA run."""

import argparse
import json
from collections import Counter
from pathlib import Path

from plot_comparison import GRID, INK, MUTED, PAPER, new_chart, plt


CATEGORIES = {"code": "Код", "general_logic": "Общий диалог и логика",
              "rag": "Чтение источников", "board": "Доска SHADOWGRAPH"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verbatim(text):
    return "\n".join("    "+line for line in text.splitlines()) if text.strip() else "_Пустой ответ._"


def report(run, output):
    measured=read(run/"eval-loss.json")
    files={int(path.stem.split("-")[-1]):path for path in run.glob("generations-*.json")}
    status=read(run/"progress.json")
    output.mkdir(parents=True,exist_ok=True)
    text=["# Синапс 300M · обучение диалогу","",
          f"Состояние прогона — `{status['phase']}`. Последний зарегистрированный шаг — {status.get('step',0)} из {status['total']}.",
          "", "Ошибка считается по токенам реплик ассистента в отложенных диалогах. Ниже приведены прямые ответы модели на фиксированный набор из 40 вопросов.",
          "", "| Контрольная точка | Eval loss | Сгенерировано ответов |", "| --- | ---: | --- |"]
    for measure in measured:
        step=measure["step"]
        data=read(files[step]) if step in files else []
        text.append(f"| {step} | {measure['evalLoss']:.4f} | {len(data)}/40 |")
    if len(measured)>1:
        chart,ax=new_chart("Синапс 300M · контрольная ошибка","CUDA · loss по токенам ответов ассистента",(9.5,4.5))
        ax.plot([item["step"] for item in measured],[item["evalLoss"] for item in measured],
                color="#9dc6ee",marker="o",lw=2.0)
        ax.set_xlabel("Шаг оптимизатора",color=MUTED)
        ax.set_ylabel("Eval loss",color=MUTED)
        ax.grid(axis="y",color=GRID)
        chart.savefig(output/"eval-loss.png",facecolor=PAPER)
        plt.close(chart)
        text.extend(["","![Контрольная ошибка](eval-loss.png)"])
    if 0 in files:
        baseline=read(files[0])
        latest_step=max(files)
        later=read(files[latest_step])
        if len(baseline)!=40 or len(later)!=len(baseline) or any(
            left["question"]!=right["question"] or left["category"]!=right["category"]
            for left,right in zip(baseline,later)
        ):
            raise ValueError("Generation reports have inconsistent case lists")
        counts=Counter(row["category"] for row in baseline)
        assert counts==dict.fromkeys(CATEGORIES,10)
        text.extend(["","## Ответы",f"Контрольная точка для сравнения — {latest_step}."])
        for i,(left,right) in enumerate(zip(baseline,later),1):
            text.extend(["",f"### {i}. {CATEGORIES[left['category']]}","",left["question"],"",
                         "**Ожидаемые признаки ответа**","",verbatim(left["reference"]),"",
                         "**До обучения**","",verbatim(left["answer"])])
            if latest_step:
                text.extend(["","**После обучения к указанному шагу**","",verbatim(right["answer"])])
    (output/"README.md").write_text("\n".join(text)+"\n",encoding="utf-8")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    report(args.run,args.output)
