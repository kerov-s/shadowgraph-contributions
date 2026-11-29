"""Evaluate raw ONNX answers on held-out synthetic boards."""

import argparse
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort

from corpus import chat_tokens, load_tokenizer, read_jsonl
from verify_board import fold, violations


def evaluate(folder, examples):
    metadata = json.loads((folder / "model.json").read_text(encoding="utf-8"))
    tokenizer = load_tokenizer(folder / "tokenizer.json")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(str(folder / "synapse.onnx"), sess_options=options, providers=["CPUExecutionProvider"])
    cache_names = [item.name for item in session.get_inputs() if item.name.startswith("past_")]
    empty = np.zeros((1, metadata["kvHeads"], 0, metadata["headWidth"]), dtype=np.float32)
    results = []
    for record, _ in read_jsonl([examples]):
        system, question, expected = record["messages"][:3]
        context = json.loads(question["content"])
        tokens, _ = chat_tokens(tokenizer, [system, question], reply=True)
        state = dict.fromkeys(cache_names, empty)
        new_tokens = []
        for _ in range(44):
            logits, *cache = session.run(None, {"tokens": np.array([tokens], dtype=np.int64), **state})
            allowed = logits[0, 0, :metadata["tokenizerSize"]].copy()
            allowed[[0, 1, 3, 4, 5, 6]] = -np.inf
            token = int(allowed.argmax())
            if token == 2:
                break
            new_tokens.append(token)
            if len(new_tokens) >= 8 and new_tokens[-8:-4] == new_tokens[-4:]:
                break
            tokens = [token]
            state = dict(zip(cache_names, cache))
        answer = tokenizer.decode(new_tokens).strip()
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    parser.add_argument("examples", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.model, args.examples), ensure_ascii=False, indent=2))
