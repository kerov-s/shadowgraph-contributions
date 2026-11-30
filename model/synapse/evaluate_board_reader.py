"""Evaluate the trained question reader on synthetic graphs."""

import argparse
import json
import time
from pathlib import Path

import torch

from board_reader import STATUSES, answer_from_board, load_reader
from compare import cases, check


def multi_person_boards():
    names = (
        ("Светлана Астахова", "Борис Карпов"),
        ("Евгений Озеров", "Полина Уварова"),
        ("Леонид Котов", "Марта Семёнова"),
        ("Андрей Лебедев", "Тамара Белова"),
    )
    for index, (first, second) in enumerate(names, 1):
        records = (
            (first, "Фарватер", "Сметчик", 39000 + index * 900, "RUB", "unreviewed"),
            (second, "Высота", "Водитель", 68000 + index * 1100, "KZT", "confirmed"),
        )
        cards, links, materials = [], [], []
        facts = {}
        for n, (name, employer, role, amount, currency, status) in enumerate(records, 1):
            owner = f"p{n}"
            office, job, pay = (f"{prefix}{n}" for prefix in ("firm", "job", "pay"))
            filename = f"выписка-{index}-{n}.txt"
            line = 4 + index + n
            cards.extend([
                {"id": owner, "label": name, "type": "person"},
                {"id": office, "label": employer, "type": "organization", "status": "confirmed"},
                {"id": job, "label": role, "type": "employment", "status": "confirmed", "source": filename},
                {"id": pay, "label": f"{amount} {currency} / месяц", "type": "income", "status": status},
            ])
            links.extend({"from": owner, "to": link} for link in (office, job, pay))
            materials.append({"name": filename, "position": line, "excerpt": f"{name} — {role}."})
            facts[name] = {"company": employer + ".", "role": role + ".",
                           "income": f"{amount} {currency} / месяц. {STATUSES[status]}",
                           "status": STATUSES[status], "source": f"{filename}, строка {line}."}
        date = f"2021-02-{16 + index}"
        cards.append({"id": "date", "label": date, "type": "date", "status": "confirmed"})
        context = {"cards": cards, "links": links, "materials": materials, "sampledFiles": index % 2 == 0}
        target = first if index % 2 else second
        questions = [
            ("company", f"Кто нанимает {target}?", facts[target]["company"]),
            ("role", f"Какую должность занимает {target}?", facts[target]["role"]),
            ("income", f"Каков ежемесячный доход {target}?", facts[target]["income"]),
            ("source", f"В каком документе записано, кем является {target}?", facts[target]["source"]),
            ("status", f"Как отметили проверку суммы для {target}?", facts[target]["status"]),
            ("date", "Каким днём датировано событие?", date + "."),
            ("partial" if context["sampledFiles"] else "missing", f"Известен ли домашний адрес {target}?",
             "В просмотренных материалах не найдено." if context["sampledFiles"] else "В материалах доски этих сведений нет."),
        ]
        for task, question, expected in questions:
            yield task, {"question": question, **context}, expected


def evaluate(predict, examples):
    results = []
    for index, task, context, expected in examples:
        question = context["question"]
        intent = predict(question)
        answer = answer_from_board(intent, context)
        results.append({"case": index, "task": task, "question": question, "expected": expected,
                        "intent": intent, "intentCorrect": intent == ("missing" if task == "partial" else task),
                        "answer": answer, "pass_": check(task, context, expected, answer)})
    return results


def main(args):
    torch.set_num_threads(args.threads)
    predict, step = load_reader(args.checkpoint, args.tokenizer, use_explicit_intent=args.grounded_routing)
    standard = [(index, record["task"], json.loads(record["messages"][1]["content"]), record["messages"][2]["content"])
                for index, record in cases(args.data, args.per_task)]
    mixed = [(index, task, context, expected)
             for index, (task, context, expected) in enumerate(multi_person_boards(), 1)]
    start = time.perf_counter()
    # The published 24-question chart takes the first three rows of each category.
    preview = [index for index, _ in cases(args.data, 3)]
    results = {"step": step, "groundedRouting": args.grounded_routing, "previewCases": preview,
               "standard": evaluate(predict, standard), "mixed": evaluate(predict, mixed)}
    results["seconds"] = round(time.perf_counter() - start, 2)
    args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name in ("standard", "mixed"):
        rows = results[name]
        print(f"{name}: {sum(row['pass_'] for row in rows)}/{len(rows)} answers, "
              f"{sum(row['intentCorrect'] for row in rows)}/{len(rows)} intents", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--tokenizer", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--per-task", type=int, default=8)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--grounded-routing", action="store_true")
    args = parser.parse_args()
    if min(args.threads, args.per_task) < 1:
        parser.error("Pass positive thread and case counts")
    main(args)
