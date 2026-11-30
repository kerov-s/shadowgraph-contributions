"""Answer a factual question using the trained Synapse 300M reader and local board data."""

import argparse
import json
from pathlib import Path

import torch

from board_reader import answer_from_board, load_reader
from run import positive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--tokenizer", type=Path, required=True)
    parser.add_argument("--board", type=Path, required=True, help="JSON context with cards, links and materials")
    parser.add_argument("--question", required=True)
    parser.add_argument("--subject-id", help="Card ID already identified in the dialogue")
    parser.add_argument("--threads", type=positive, default=4)
    parser.add_argument("--model-only-routing", action="store_true")
    args = parser.parse_args()
    try:
        context = json.loads(args.board.read_text(encoding="utf-8-sig"))
        if not isinstance(context, dict) or not all(isinstance(context.get(key, []), list)
                                                     for key in ("cards", "links", "materials")):
            raise ValueError("Board must contain arrays of cards, links and materials")
        context["question"] = args.question
        if args.subject_id:
            context["subjectId"] = args.subject_id
        torch.set_num_threads(args.threads)
        predict, _ = load_reader(args.checkpoint, args.tokenizer, use_explicit_intent=not args.model_only_routing)
        print(answer_from_board(predict(args.question), context))
    except (ValueError, OSError) as error:
        parser.exit(2, f"Synapse: {error}\n")


if __name__ == "__main__":
    main()
