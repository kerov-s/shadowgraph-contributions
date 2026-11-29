"""Score each engine against the same held-out board facts."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from verify_board import fold, violations


def number_format(text):
    text = re.sub(r"(?<=\d)[ \xA0\u202f](?=\d{3}\b)", "", text)
    return re.sub(r"\b(\d{2})\.(\d{2})\.(\d{4})\b", r"\3-\2-\1", text)


STATUSES = {
    "подтверждено.": r"\bподтвержден[аоы]?\b|\bчислит\w*\s+(?:как\s+)?проверен\w*",
    "не проверено.": r"не\s+(?:проверен|подтвержден)\w*|непроверен\w*|unreviewed|не\s+числит\w*\s+(?:как\s+)?проверен\w*",
    "сомнительно.": r"сомнительн\w*|под сомнением|doubtful",
    "ошибка.": r"ошиб\w*|недействительн\w*|некорректн\w*",
}


def check(task, context, expected, answer):
    normalized = number_format(answer)
    # Literal-name checks suit SFT admission, while this benchmark accepts declined names.
    issues = set(violations(context, normalized)) - {"unsupported name"}
    if not normalized.strip() or issues:
        return False
    actual = fold(normalized)
    expected = fold(number_format(expected))
    if task in ("missing", "partial"):
        absence = re.search(r"нет\b|не\s+(?:найден|указан|приведен|содерж|извест)\w*|отсутств\w*", actual)
        scope = re.search(r"просмотренн|доступн|предоставлен|передан|частичн|выборк", actual)
        return bool(absence and (scope or task == "missing"))
    if task == "status" or expected == "ошибка.":
        if expected == "подтверждено." and re.search(STATUSES["не проверено."], actual):
            return False
        return bool(re.search(STATUSES[expected], actual))
    if task == "income":
        amount, currency, _ = expected.split(maxsplit=2)
        alias = "руб" if currency == "rub" else "тенге"
        if not re.search(rf"\b{amount}\b", actual) or currency not in actual and alias not in actual:
            return False
        status = next(label for label in STATUSES if expected.endswith(label))
        return check("status", context, status, answer)
    if task == "source":
        filename, line = expected.removesuffix(".").split(", строка ")
        return filename in actual and bool(re.search(rf"строк\w*\s*[:№#]?\s*{line}\b", actual))
    return bool(re.search(r"(?<![\w-])" + re.escape(expected.removesuffix(".")) + r"(?![\w-])", actual))


def cases(path, per_task):
    count = Counter()
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        record = json.loads(line)
        task = record["task"]
        if count[task] < per_task:
            count[task] += 1
            yield i, record


def small_answerer(folder):
    import numpy as np
    import onnxruntime as ort
    from corpus import END, SPECIAL, chat_tokens, load_tokenizer

    metadata = json.loads((folder / "model.json").read_text(encoding="utf-8"))
    tokenizer = load_tokenizer(folder / "tokenizer.json")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(folder / "synapse.onnx"), sess_options=options, providers=["CPUExecutionProvider"])
    names = [value.name for value in session.get_inputs() if value.name.startswith("past_")]
    empty = np.zeros((1, metadata["kvHeads"], 0, metadata["headWidth"]), dtype=np.float32)

    def answer(messages):
        tokens, _ = chat_tokens(tokenizer, messages, reply=True)
        if len(tokens) + 38 > metadata["context"]:
            raise ValueError("Input exceeds the model context")
        state = dict.fromkeys(names, empty)
        output = []
        for _ in range(38):
            logits, *cache = session.run(None, {"tokens": np.asarray([tokens], dtype=np.int64), **state})
            allowed = logits[0, 0, :metadata["tokenizerSize"]].copy()
            allowed[[item for item in range(len(SPECIAL)) if item != END]] = -np.inf
            token = int(allowed.argmax())
            if token == END:
                break
            output.append(token)
            if len(output) >= 8 and output[-8:-4] == output[-4:]:
                break
            tokens = [token]
            state = dict(zip(names, cache))
        return tokenizer.decode(output).strip()

    return answer


def qwen_answerer(url, threads):
    parsed = urlparse(url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("The Ollama benchmark requires a local HTTP endpoint")

    def answer(messages):
        payload = {"model": "qwen3.5:9b", "messages": messages, "think": False, "stream": False,
                   "keep_alive": "10m", "options": {"num_gpu": 0, "num_thread": threads, "num_ctx": 2048,
                                                     "num_predict": 38, "temperature": 0, "seed": 42}}
        request = Request(url, data=json.dumps(payload).encode("utf-8"),
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=150) as response:
            result = json.load(response)
        if result["model"] != "qwen3.5:9b":
            raise ValueError("Ollama returned a different model")
        return result["message"]["content"].strip()

    return answer


def run(args):
    saved = {}
    existing = args.rescore or args.resume
    if existing:
        saved = {row["case"]: row for row in json.loads(existing.read_text(encoding="utf-8"))}
        if args.rescore and not saved:
            raise ValueError("No saved responses to score")
    if not args.rescore:
        answer = qwen_answerer(args.url, args.threads) if args.engine == "qwen" else small_answerer(args.model)
    results = []
    for index, record in cases(args.data, args.per_task):
        task = record["task"]
        system, user, target = record["messages"]
        context = json.loads(user["content"])
        entry = {"case": index, "task": task, "question": context["question"], "expected": target["content"]}
        if args.rescore and index not in saved:
            continue
        try:
            prior = saved.get(index)
            if prior:
                if any(prior[key] != value for key, value in entry.items()):
                    raise ValueError(f"Saved response {index} belongs to a different test case")
                if "answer" in prior:
                    text = prior["answer"]
                elif args.rescore:
                    raise ValueError(prior["error"])
                else:
                    text = answer([system, user])
            else:
                text = answer([system, user])
            entry.update(answer=text, pass_=check(task, context, target["content"], text))
        except (URLError, TimeoutError, ValueError) as error:
            entry.update(error=str(error), pass_=None)
        results.append(entry)
        print(f"{args.engine} {index:02d} {task}: {entry['pass_']}", flush=True)
        args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", choices=("small", "qwen"), required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--per-task", type=int, default=3)
    parser.add_argument("--model", type=Path)
    previous = parser.add_mutually_exclusive_group()
    previous.add_argument("--rescore", type=Path)
    previous.add_argument("--resume", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:11434/api/chat")
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    if ((args.engine == "small" and not args.model and not args.rescore)
            or min(args.per_task, args.threads) < 1):
        parser.error("Pass --model for small and positive values for --per-task and --threads")
    run(args)
