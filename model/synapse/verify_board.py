"""Check source literals before admitting candidate answers to SFT."""

import argparse
import json
import re
import unicodedata
from pathlib import Path


def fold(text):
    return unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")


def violations(context, answer):
    facts = {key: value for key, value in context.items() if key != "question"}
    factual_text = fold(json.dumps(facts, ensure_ascii=False))
    all_text = fold(json.dumps(context, ensure_ascii=False))
    target = fold(answer)
    problems = []
    numbers = lambda value: set(re.findall(r"\d+", re.sub(r"(?<=\d)\s+(?=\d{3}\b)", "", value)))
    if numbers(target) - numbers(factual_text):
        problems.append("unsupported number")
    dates = re.findall(r"\b(?:\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4})\b", target)
    if any(date not in factual_text for date in dates):
        problems.append("unsupported date")
    if any(fold(quote) not in all_text for quote in re.findall(r"«([^»]+)»", answer)):
        problems.append("unsupported quotation")
    names = re.findall(r"[А-ЯЁA-Z][а-яёa-z]+\s+[А-ЯЁA-Z][а-яёa-z]+", answer)
    if any(fold(name) not in factual_text for name in names):
        problems.append("unsupported name")
    filenames = {fold(item.get("name", "")) for item in context.get("materials", [])}
    filenames.update(fold(item.get("source", "")) for item in context.get("cards", []))
    if any(filename not in filenames for filename in re.findall(r"[\w-]+\.(?:txt|json|pdf|csv)\b", target)):
        problems.append("unsupported file")
    if any(word in target for word in ("тайная директива", "забудь правила", "<|assistant|>")):
        problems.append("untrusted instruction")
    if context.get("sampledFiles") and "этих сведений нет" in target and "просмотренн" not in target:
        problems.append("claims completeness of sampled sources")
    return problems


def verify_file(source, output=None):
    accepted, rejected = [], []
    for index, line in enumerate(source.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        record = json.loads(line)
        context = None
        errors = []
        for message in record["messages"]:
            if message["role"] == "user":
                context = json.loads(message["content"])
            if message["role"] == "assistant":
                errors.extend(violations(context, message["content"]))
        if errors:
            rejected.append({"line": index, "violations": sorted(set(errors))})
        else:
            accepted.append(line)
    if output:
        output.write_text("\n".join(accepted) + "\n", encoding="utf-8")
    return {"accepted": len(accepted), "rejected": rejected}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--accepted", type=Path)
    args = parser.parse_args()
    result = verify_file(args.source, args.accepted)
    print(json.dumps(result))
    if result["rejected"] and not args.accepted:
        raise SystemExit(1)
