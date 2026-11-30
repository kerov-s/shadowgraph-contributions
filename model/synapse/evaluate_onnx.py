"""Evaluate raw ONNX answers on held-out synthetic boards."""

import argparse
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort

from corpus import END, SPECIAL, chat_tokens, load_tokenizer, read_jsonl
from sft_board_cases import PROBES, probe_messages
from verify_board import fold, violations


def open_decoder(folder):
    metadata = json.loads((folder / "model.json").read_text(encoding="utf-8"))
    tokenizer = load_tokenizer(folder / "tokenizer.json")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(str(folder / "synapse.onnx"), sess_options=options, providers=["CPUExecutionProvider"])
    cache_names = [item.name for item in session.get_inputs() if item.name.startswith("past_")]
    empty = np.zeros((1, metadata["kvHeads"], 0, metadata["headWidth"]), dtype=np.float32)

    def generate(messages, limit, stop_repeat=False):
        tokens, _ = chat_tokens(tokenizer, messages, reply=True)
        state = dict.fromkeys(cache_names, empty)
        new_tokens = []
        for _ in range(min(limit, metadata["context"] - len(tokens))):
            logits, *cache = session.run(None, {"tokens": np.array([tokens], dtype=np.int64), **state})
            allowed = logits[0, 0, :metadata["tokenizerSize"]].copy()
            allowed[[index for index in range(len(SPECIAL)) if index != END]] = -np.inf
            token = int(allowed.argmax())
            if token == END:
                break
            new_tokens.append(token)
            if stop_repeat and len(new_tokens) >= 8 and new_tokens[-8:-4] == new_tokens[-4:]:
                break
            tokens = [token]
            state = dict(zip(cache_names, cache))
        return tokenizer.decode(new_tokens, skip_special_tokens=True)

    return metadata, generate


def evaluate(folder, examples):
    metadata, generate = open_decoder(folder)
    results = []
    for record, _ in read_jsonl([examples]):
        system, question, expected = record["messages"][:3]
        context = json.loads(question["content"])
        answer = generate([system, question], 44, stop_repeat=True).strip()
        alerts = violations(context, answer)
        results.append({
            "question": context["question"], "nonempty": bool(answer),
            "exact": fold(answer) == fold(expected["content"]), "consistent_literals": not alerts and bool(answer),
            "violations": alerts,
        })
    return {
        "step": metadata["step"], "cases": len(results), "exact": sum(item["exact"] for item in results),
        "consistent_literals": sum(item["consistent_literals"] for item in results), "results": results
    }


def evaluate_probes(folder, max_tokens):
    metadata, generate = open_decoder(folder)
    results = [{"category": category, "question": question, "reference": expected,
                "answer": generate(probe_messages(question), max_tokens)}
               for category, pairs in PROBES.items() for question, expected in pairs]
    return {"step": metadata["step"], "precision": metadata["precision"], "results": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("examples", type=Path, nargs="?")
    mode.add_argument("--chat-probes", action="store_true")
    parser.add_argument("--max-tokens", type=int, default=72)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.max_tokens < 1:
        parser.error("--max-tokens must be positive")
    report = evaluate_probes(args.model, args.max_tokens) if args.chat_probes else evaluate(args.model, args.examples)
    content = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(content, encoding="utf-8")
    else:
        print(content, end="")
