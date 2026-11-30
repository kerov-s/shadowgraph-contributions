"""Train Synapse to identify board questions and read the matching evidence."""

import argparse
import json
import math
import random
import re
import time
from dataclasses import asdict
from pathlib import Path

import torch
from torch.nn import functional as F

from corpus import BOS, END, load_tokenizer, plain_text, read_jsonl, tokenize, tokenizer_hash
from network import PROFILES, Config, Synapse, parameter_count
from reader_phrases import training_questions
from run import checkpoint_read, checkpoint_save, decimal, learning_rate_factor, positive


CONFIG = PROFILES["300m"]
TASKS = {
    "company": (
        "Где сейчас трудится {name}?", "Укажи работодателя {name}.", "Как называется фирма, где занят {name}?",
        "Покажи организацию, с которой {name} связана по работе.", "На какую компанию работает {name}?",
        "Есть ли сведения о месте работы {name}?", "Что известно о работодателе?",
        "В какой организации числится {name}?", "Найди компанию, в которой работает этот человек.",
    ),
    "income": (
        "Какую зарплату получает {name}?", "Назови доход этого человека в месяц.", "Какая ставка у {name}?",
        "Что записано о размере заработка {name}?", "Сколько получает {name} ежемесячно?",
        "Покажи цифру дохода и валюту.", "Какой оклад указан в записи?", "Выведи сумму зарплаты.",
        "Сумма и валюта по карточке дохода {name}.",
    ),
    "role": (
        "Какая специальность у {name}?", "Найди название должности {name}.", "На какой позиции работает {name}?",
        "Чем зарабатывает {name}, какая у него должность?", "Кем устроен этот человек?",
        "Как называется профессия в записи?", "Какая роль у {name} в штате?", "Что известно о должности {name}?",
        "Покажи работу человека, конкретно его профессию.",
    ),
    "date": (
        "На какую дату приходится событие?", "Покажи день события.", "Когда случилось это событие?",
        "Найди запись с датой происшествия.", "Когда событие внесли в реестр?", "Что известно о дате регистрации?",
        "Какая дата регистрации на карточке?", "В какой день зарегистрировали событие?",
        "Какой день отмечен в записи о событии?",
    ),
    "source": (
        "Дай ссылку на файл, где записана должность {name}.", "Откуда взяли профессию {name}?",
        "Нужны документ и номер строки для записи о работе.", "Где это написано, покажи файл и строку.",
        "Назови документ-источник роли.", "На какой материал опирается запись о профессии?",
        "Из какого файла взяли должность и на какой строке?", "Где прочитать первоисточник должности?",
        "Покажи основание записи о работе, название файла и строку.",
    ),
    "missing": (
        "Есть ли домашний адрес {name}?", "Назови номер телефона {name}.", "Какой город рождения у {name}?",
        "Укажи налоговый номер человека.", "Как связаться с {name} по телефону?", "Где живёт человек?",
        "Какое место рождения записано для {name}?", "Укажи номер паспорта.", "Покажи номер контракта.",
        "Чему равен ИНН?", "Есть ли адрес или телефон?", "В каком городе родился этот человек?",
    ),
    "status": (
        "Проверяли ли запись о зарплате?", "Можно ли считать доход подтверждённым?",
        "Насколько надёжна запись о ставке?", "Есть ли отметка проверки по сумме?",
        "Покажи статус сведений об окладе.", "Статус достоверности у карточки дохода?",
        "Ставку подтвердили или она сомнительная?", "Кто-то проверил эту сумму?",
        "Что сказано о проверке зарплаты {name}?",
    ),
}
VALIDATION = {
    "company": ("Назови предприятие, в котором человек занимает должность.", "Назови место трудоустройства {name}."),
    "income": ("Сколько составляет заработная плата?", "Каков денежный размер ставки {name}?"),
    "role": ("Назови, кем числится {name}.", "Укажи профессию, указанную у этого человека."),
    "date": ("Назови календарную дату события.", "Событие зарегистрировали в какой день?"),
    "source": ("Покажи, где в файле найти подтверждающую запись о должности.", "Укажи строку документа о профессии."),
    "missing": ("Где именно появился на свет {name}?", "Подскажи телефонный номер этого человека."),
    "status": ("Правдивость записи о доходе кто-то подтвердил?", "Прошла ли запись о ставке проверку?"),
}
NAMES = ("Анна Зеленина", "Михаил Тарусов", "Илья Зорин", "Николай Речной", "Вера Лескова",
         "Людмила Князева", "Дмитрий Ветров", "Ирина Морозова", "Олег Ланской", "Нина Осипова")
VALIDATION_NAMES = ("Валентин Калинин", "Галина Сметанина", "Григорий Устинов", "Юлия Дубова")
STATUSES = {"confirmed": "Подтверждено.", "unreviewed": "Не проверено.",
            "doubtful": "Сомнительно.", "error": "Ошибка."}
CARD_TYPE = {"company": "organization", "income": "income", "role": "employment",
             "date": "date", "status": "income", "source": "employment"}


def augmented_phrases():
    vocabulary = {
        "company": ("предприятие", "место трудоустройства", "компанию-работодателя", "организацию"),
        "income": ("размер зарплаты", "сумму месячного дохода", "сумму выплаты", "оклад и валюту"),
        "role": ("профессию", "занимаемую должность", "штатную роль", "специальность"),
        "date": ("число регистрации события", "день события", "дату происшествия", "дату записи события"),
        "source": ("название файла и строку", "основание записи о должности", "ссылку на исходную запись о профессии", "строку материала о работе"),
        "missing": ("номер телефона", "место рождения", "домашний адрес", "ИНН", "номер трудового договора"),
        "status": ("статус проверки суммы", "метку достоверности оклада", "статус карточки дохода", "подтверждение выплаты"),
    }
    prompts = (
        "Покажи {fact} для {{name}}.", "Нужно найти {fact} в сведениях о {{name}}.",
        "Можно увидеть {fact} по записи {{name}}?", "Посмотри по доске и укажи {fact}.",
    )
    return {label: phrases + tuple(prompt.format(fact=fact) for fact in vocabulary[label] for prompt in prompts)
            for label, phrases in TASKS.items()}


def small_layer_map(layers, small_layers):
    return {index * layers // small_layers: index for index in range(small_layers)}


def expand_small(state):
    before = Config(**state["config"])
    if before.width != CONFIG.width or before.vocabulary != CONFIG.vocabulary or before.layers >= CONFIG.layers:
        raise ValueError("Expected the original Synapse small checkpoint")
    model = Synapse(CONFIG)
    weights = state["model"]
    with torch.no_grad():
        model.embedding.weight.copy_(weights["embedding.weight"])
        model.norm.weight.copy_(weights["norm.weight"])
        source_layers = small_layer_map(CONFIG.layers, before.layers)
        for index, block in enumerate(model.blocks):
            block.down.weight.zero_()
            if index not in source_layers:
                block.attention.output.weight.zero_()
                continue
            prefix = f"blocks.{source_layers[index]}."
            for name, parameter in block.named_parameters():
                old = weights[prefix + name]
                if name == "up.weight":
                    for output, source in zip(parameter.chunk(2), old.chunk(2)):
                        output[:before.feedforward].copy_(source)
                elif name == "down.weight":
                    parameter[:, :before.feedforward].copy_(old)
                else:
                    parameter.copy_(old)
    return model


def examples(tokenizer, phrases, names):
    rows = []
    for label, variants in phrases.items():
        for variant in variants:
            for name in names if "{name}" in variant else names[:1]:
                question = variant.format(name=name)
                rows.append((encode(tokenizer, question), tuple(TASKS).index(label)))
    return rows


def encode(tokenizer, question):
    return [BOS, *tokenize(tokenizer, question.strip())[:126], END]


def batch(rows):
    width = max(map(lambda row: len(row[0]), rows))
    tokens = torch.tensor([ids + [0] * (width - len(ids)) for ids, _ in rows])
    positions = torch.tensor([len(ids) - 1 for ids, _ in rows])
    labels = torch.tensor([label for _, label in rows])
    return tokens, positions, labels


def logits(model, output_ids, tokens, positions):
    mask = torch.arange(tokens.shape[1])[None, :] == positions[:, None]
    result, _ = model(tokens, logits_mask=mask)
    return result.index_select(1, output_ids)


@torch.inference_mode()
def validate(model, output_ids, rows):
    model.eval()
    total = correct = 0
    for offset in range(0, len(rows), 4):
        tokens, positions, labels = batch(rows[offset:offset + 4])
        result = logits(model, output_ids, tokens, positions)
        total += F.cross_entropy(result, labels, reduction="sum").item()
        correct += int((result.argmax(dim=-1) == labels).sum())
    model.train()
    return {"loss": total / len(rows), "correct": correct, "total": len(rows)}


def decision_tokens(tokenizer):
    ids = [tokenize(tokenizer, str(index)) for index in range(len(TASKS))]
    if any(len(value) != 1 for value in ids) or len({value[0] for value in ids}) != len(ids):
        raise ValueError("Tokenizer must encode each decision as one unique token")
    return torch.tensor([value[0] for value in ids])


def reader_optimizer(model, learning_rate, weight_decay):
    inherited = set(small_layer_map(model.config.layers, PROFILES["small"].layers))
    base = [*model.embedding.parameters(), *model.norm.parameters()]
    added = []
    for index, block in enumerate(model.blocks):
        group = base if index in inherited else added
        group.extend(block.parameters())
    return torch.optim.AdamW(
        [{"params": base, "lr": learning_rate * 0.2}, {"params": added, "lr": learning_rate}],
        betas=(0.9, 0.95), weight_decay=weight_decay, foreach=False,
    )


def train(args):
    tokenizer = load_tokenizer(args.tokenizer)
    fingerprint = tokenizer_hash(args.tokenizer)
    torch.manual_seed(730)
    output_ids = decision_tokens(tokenizer)
    validation = examples(tokenizer, VALIDATION, VALIDATION_NAMES)
    train_rows = examples(tokenizer, augmented_phrases() if args.augment else TASKS, NAMES)
    if args.varied:
        for task, questions in training_questions():
            train_rows.extend((encode(tokenizer, question), tuple(TASKS).index(task)) for question in questions)
    text_count = 0
    if args.texts:
        for row, where in read_jsonl([args.texts]):
            task = row.get("task")
            if task not in TASKS:
                raise ValueError(f"{where}: unknown task")
            train_rows.append((encode(tokenizer, plain_text(row, where)), tuple(TASKS).index(task)))
            text_count += 1
        if not text_count:
            raise ValueError("The text corpus is empty")
    overlap = {tuple(ids) for ids, _ in validation}
    buckets = [dict() for _ in TASKS]
    for ids, label in train_rows:
        if tuple(ids) not in overlap:
            buckets[label][tuple(ids)] = (ids, label)
    pools = [list(bucket.values()) for bucket in buckets]

    state = checkpoint_read(args.initialize)
    if state["tokenizer_sha256"] != fingerprint:
        raise ValueError("Tokenizer does not match the source checkpoint")
    parent_step = None
    if state["config"] == asdict(CONFIG):
        if state.get("tasks") != list(TASKS):
            raise ValueError("The checkpoint uses different tasks")
        parent_step = state["step"]
        with torch.device("meta"):
            model = Synapse(CONFIG)
        model.load_state_dict(state["model"], assign=True)
    else:
        model = expand_small(state)
    del state
    optimizer = reader_optimizer(model, args.learning_rate, args.weight_decay)
    peak_rates = [group["lr"] for group in optimizer.param_groups]
    warmup = min(args.steps, max(1, round(args.steps * args.warmup)))
    rng = random.Random(730)
    classes = list(range(len(pools)))
    examples_seen = 0

    def balanced_row():
        nonlocal examples_seen
        if examples_seen % len(classes) == 0:
            rng.shuffle(classes)
        label = classes[examples_seen % len(classes)]
        examples_seen += 1
        return rng.choice(pools[label])

    def save(name, step):
        checkpoint_save(directory / name, {
            "version": 1, "config": asdict(CONFIG), "model": model.state_dict(),
            "step": step, "tokenizer_sha256": fingerprint, "tasks": list(TASKS),
        })

    directory = args.output
    directory.mkdir(parents=True, exist_ok=True)
    history_path = directory / "training.json"
    if any((directory / name).exists() for name in ("initial.pt", "best.pt", "last.pt", "training.json")):
        raise FileExistsError("Choose a new output directory")
    start = time.perf_counter()
    history = [{"step": 0, **validate(model, output_ids, validation)}]
    save("initial.pt", 0)
    print(json.dumps(history[-1]), flush=True)
    best = (-1, float("-inf"))
    best_step = 0

    for step in range(1, args.steps + 1):
        optimizer.zero_grad(set_to_none=True)
        factor = learning_rate_factor(step, args.steps, warmup)
        for group, peak in zip(optimizer.param_groups, peak_rates):
            group["lr"] = peak * factor
        for _ in range(args.accumulate):
            tokens, positions, targets = batch([balanced_row() for _ in range(args.batch_size)])
            loss = F.cross_entropy(logits(model, output_ids, tokens, positions), targets,
                                   label_smoothing=args.label_smoothing)
            if not math.isfinite(loss.item()):
                raise ValueError("Training loss is not finite")
            (loss / args.accumulate).backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
        optimizer.step()
        if step % args.evaluate_every == 0 or step == args.steps:
            scores = validate(model, output_ids, validation)
            history.append({"step": step, **scores, "lr": optimizer.param_groups[-1]["lr"]})
            print(json.dumps(history[-1]), flush=True)
            rank = (scores["correct"], -scores["loss"])
            if rank > best:
                best = rank
                best_step = step
                save("best.pt", step)
            if step == args.steps:
                save("last.pt", step)
            history_path.write_text(json.dumps({
                "parameters": parameter_count(CONFIG), "trainingExamples": sum(map(len, pools)),
                "examplesByIntent": dict(zip(TASKS, map(len, pools))), "trainingTexts": text_count,
                "seconds": round(time.perf_counter() - start, 1), "parentStep": parent_step,
                "bestStep": best_step, "effectiveBatch": args.batch_size * args.accumulate,
                "examplesSeen": examples_seen, "warmupSteps": warmup, "weightDecay": args.weight_decay,
                "labelSmoothing": args.label_smoothing, "history": history,
            }, indent=2) + "\n", encoding="utf-8")


NAME_WORD = re.compile(r"[^\W\d_]+")
NAME_ENDING = re.compile(r"(?:иями|ьями|ами|ями|ием|ьев|ьям|ьях|ого|ому|ыми|ими|иею|ией|"
                         r"овичем|евичем|овичу|евичу|овича|евича|овиче|евиче)$")
NAME_INFLECTION = re.compile(r"(?:ий|ия|ию|ой|ей|ом|ем|ым|им|а|я|у|ю|ы|и|е)$")


def name_words(text):
    return NAME_WORD.findall(str(text or "").casefold().replace("ё", "е"))


def name_stem(word):
    patronymic = re.fullmatch(r"(.+(?:ович|евич|евичн|овн|евн|ичн))(?:ем|ой|у|а|е|ы)?", word)
    if patronymic:
        return patronymic[1]
    shortened = NAME_ENDING.sub("", word)
    if shortened == word:
        shortened = NAME_INFLECTION.sub("", word)
    return shortened if len(shortened) >= 3 else word


def named_people(cards, question):
    words = name_words(question)
    stems = [name_stem(word) for word in words]
    matches = {}
    for card in cards:
        if card.get("type") != "person":
            continue
        name = name_words(card.get("label"))
        if len(name) < 2:
            continue
        expected = [name_stem(word) for word in name]
        for start in range(len(words) - len(name) + 1):
            stop = start + len(name)
            if stems[start:stop] != expected:
                continue
            score = (len(name), sum(left == right for left, right in zip(words[start:stop], name)))
            key = (start, stop)
            best, people = matches.get(key, (None, []))
            if best is None or score > best:
                matches[key] = (score, [card["id"]])
            elif score == best:
                people.append(card["id"])
    return {person for (start, stop), (_, people) in matches.items()
            if not any(left <= start and stop <= right and (left, right) != (start, stop)
                       for left, right in matches)
            for person in people}


def answer_from_board(intent, context):
    missing = ("В просмотренных материалах не найдено." if context.get("sampledFiles")
               else "В материалах доски этих сведений нет.")
    board_cards = context.get("cards", [])
    if intent == "missing":
        question = " ".join(name_words(context.get("question")))
        other_types = {
            "address": r"\b(?:адрес|прописк)\w*\b",
            "phone": r"\b(?:телефон|контактный номер)\w*\b",
            "birthplace": r"\b(?:место|город) рождения\b|\bгде родил\w+\b",
            "inn": r"\bинн\b",
            "passport": r"\bпаспорт\w*\b",
            "contract": r"\bдоговор\w*\b",
        }
        requested = {kind for kind, pattern in other_types.items() if re.search(pattern, question)}
        cards = [card for card in board_cards if card.get("type") in requested]
    else:
        cards = [card for card in board_cards if card.get("type") == CARD_TYPE[intent]]
    if not cards:
        return missing
    people = set() if intent == "date" else named_people(board_cards, context.get("question"))
    if not people and intent != "date" and re.search(
        r"\b(?:у него|у нее|его|ее|у этого человека|у этой сотрудницы)\b",
        str(context.get("question") or "").casefold().replace("ё", "е"),
    ):
        focused = context.get("subjectId")
        people = {card["id"] for card in board_cards if card.get("type") == "person" and card.get("id") == focused}
    if len(people) > 1:
        return "Уточни, о каком человеке вопрос."
    if people:
        links = [link for link in context.get("links", []) if link.get("status") != "error"]
        linked = {link.get("to") for link in links if link.get("from") in people}
        linked.update(link.get("from") for link in links if link.get("to") in people)
        cards = [card for card in cards if card.get("id") in linked]
        if not cards:
            return missing
    if len(cards) != 1:
        return "Уточни карточку. В материалах найдено несколько вариантов."
    card = cards[0]
    status = STATUSES.get(card.get("status", "unreviewed"), "Не проверено.")
    if intent == "status" or status == "Ошибка.":
        return status
    if intent == "source":
        rows = [row for row in context.get("materials", []) if row.get("name") == card.get("source") and row.get("position")]
        if len(rows) == 1:
            return f"{rows[0]['name']}, строка {rows[0]['position']}."
        return missing
    label = card.get("label", "").strip()
    if not label:
        return missing
    return f"{label.rstrip('.')}. {status}" if intent in ("income", "missing") else label.rstrip(".") + "."


def explicit_intent(question):
    text = " ".join(name_words(question))
    if re.search(r"\b(?:документ|первоисточник|файл|строк|источник)\w*\b", text) and re.search(
        r"\b(?:откуда|где|как\w*|назови|покажи|укажи|найди|нужен|нужны|дай)\b", text
    ):
        return "source"
    if re.search(r"\b(?:сумм|доход|зарплат|выплат|оклад|ставк|заработ)\w*\b", text) and re.search(
        r"\b(?:провер|подтверж|сомнен|достовер|надеж|довер|статус|метк|отме)\w*\b", text
    ):
        return "status"
    if re.search(
        r"\b(?:паспорт|прописк|телефон|инн|адрес)\w*\b|\b(?:место|город) рождения\b|\bгде родил\w+\b", text
    ):
        return "missing"
    if re.search(r"\b(?:событи|происшеств|регистрац)\w*\b", text) and re.search(
        r"\b(?:числ|днем|день|дата|дату|датир|когда|год)\w*\b", text
    ):
        return "date"
    if re.search(r"\b(?:должност|специальност|професси|кем|позици)\w*\b", text):
        return "role"
    if re.search(r"\b(?:доход|оклад|зарплат|заработ|выплат|ставк)\w*\b", text):
        return "income"
    if re.search(r"\b(?:работодател|нанима|нанял)\w*\b|\bместо трудоустройства\b", text):
        return "company"
    return None


def load_reader(path, tokenizer_path, *, use_explicit_intent=False):
    tokenizer = load_tokenizer(tokenizer_path)
    state = checkpoint_read(path)
    if state["tokenizer_sha256"] != tokenizer_hash(tokenizer_path) or state["tasks"] != list(TASKS):
        raise ValueError("Checkpoint, task list or tokenizer mismatch")
    with torch.device("meta"):
        model = Synapse(Config(**state["config"]))
    model.load_state_dict(state["model"], assign=True)
    model.eval()
    output_ids = decision_tokens(tokenizer)

    @torch.inference_mode()
    def predict(question):
        if use_explicit_intent:
            explicit = explicit_intent(question)
            if explicit:
                return explicit
        tokens = encode(tokenizer, question)
        result = logits(model, output_ids, torch.tensor([tokens]), torch.tensor([len(tokens) - 1]))
        return tuple(TASKS)[int(result.argmax())]

    return predict, state["step"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokenizer", type=Path, required=True)
    parser.add_argument("--initialize", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--steps", type=positive, default=200)
    parser.add_argument("--evaluate-every", type=positive, default=20)
    parser.add_argument("--threads", type=positive, default=4)
    parser.add_argument("--batch-size", type=positive, default=4)
    parser.add_argument("--accumulate", type=positive, default=4)
    parser.add_argument("--warmup", type=decimal, default=0.08)
    parser.add_argument("--weight-decay", type=decimal, default=0.05)
    parser.add_argument("--label-smoothing", type=decimal, default=0.05)
    parser.add_argument("--varied", action="store_true")
    parser.add_argument("--learning-rate", type=decimal, default=1e-4)
    parser.add_argument("--augment", action="store_true")
    parser.add_argument("--texts", type=Path)
    args = parser.parse_args()
    if args.learning_rate == 0:
        parser.error("Learning rate must be positive")
    if not 0 < args.warmup < 1 or not 0 <= args.label_smoothing < 1:
        parser.error("Warmup must be between 0 and 1, and label smoothing must be below 1")
    torch.set_num_threads(args.threads)
    train(args)
