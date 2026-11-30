import argparse
import json
import math
import os
import tempfile
from dataclasses import asdict
from pathlib import Path

import torch
from torch.nn import functional as F

from answers import exact_answer
from corpus import END, SPECIAL, chat_tokens, load_tokenizer, prepare, tokenizer_hash, train_tokenizer
from network import PROFILES, Config, Synapse


class PackedCorpus:
    def __init__(self, directory):
        self.meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        self.rows, self.context = self.meta["rows"], self.meta["context"]
        if (self.meta["version"] != 1 or not isinstance(self.rows, int) or self.rows < 1
                or not isinstance(self.context, int) or not 16 <= self.context <= 2048
                or self.meta["mode"] not in ("text", "chat")):
            raise ValueError("Invalid corpus metadata")
        size = self.rows * (self.context + 1)
        ids, mask = directory / "tokens.bin", directory / "targets.bin"
        if ids.stat().st_size != size * 4 or mask.stat().st_size != size:
            raise ValueError("Corpus files do not match their metadata")
        self.ids = torch.from_file(str(ids), size=size, dtype=torch.int32).view(self.rows, -1)
        self.mask = torch.from_file(str(mask), size=size, dtype=torch.uint8).view(self.rows, -1)

    def batch(self, size, random, device):
        indices = torch.randint(self.rows, (size,), generator=random)
        mask = self.mask[indices, 1:]
        end = int(mask.nonzero()[:, 1].max()) + 1
        tokens = self.ids[indices, :end + 1].long().to(device)
        supervised = mask[:, :end].bool().to(device)
        return tokens[:, :-1], tokens[:, 1:].masked_fill(~supervised, -100)


def training_loss(model, tokens, targets):
    supervised = targets != -100
    logits, _ = model(tokens, logits_mask=supervised)
    return F.cross_entropy(logits, targets[supervised])


def choose_device(requested):
    if requested == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if requested == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA is unavailable in this PyTorch installation")
    return torch.device(requested)


def learning_rate_factor(step, total, warmup):
    if step <= warmup:
        return step / warmup
    progress = (step - warmup) / (total - warmup)
    return 0.05 + 0.95 * (1 + math.cos(math.pi * progress)) / 2


def checkpoint_read(path):
    contents = torch.load(path, map_location="cpu", weights_only=True)
    if contents.get("version") != 1:
        raise ValueError("Unknown Synapse checkpoint format")
    return contents


def checkpoint_save(path, state):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".synapse-", suffix=".pt", delete=False) as temp:
        staging = Path(temp.name)
    try:
        torch.save(state, staging)
        os.replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)


@torch.no_grad()
def validation_loss(model, corpus, device, bf16):
    generator = torch.Generator().manual_seed(1701)
    model.eval()
    losses = []
    for _ in range(4):
        inputs, targets = corpus.batch(1, generator, device)
        with torch.autocast(device.type, dtype=torch.bfloat16, enabled=bf16):
            losses.append(float(training_loss(model, inputs, targets)))
    model.train()
    return sum(losses) / len(losses)


def train(args):
    if args.profile == "120b":
        raise ValueError("Use train_distributed.py with torchrun for the 120b profile.")
    config = PROFILES[args.profile]
    device = choose_device(args.device)
    if config.layers > 2 and device.type == "cpu" and not args.allow_cpu:
        raise ValueError("Use CUDA, --profile tiny, or explicitly pass --allow-cpu for CPU training.")
    corpus = PackedCorpus(args.corpus)
    validation = PackedCorpus(args.validation) if args.validation else None
    if corpus.context > config.context or corpus.meta["vocabulary"] > config.vocabulary:
        raise ValueError("The corpus context or vocabulary exceeds the model profile")
    if validation and any(validation.meta[key] != corpus.meta[key]
                          for key in ("context", "mode", "tokenizer_sha256")):
        raise ValueError("Validation data must share context, mode and tokenizer")
    args.output.mkdir(parents=True, exist_ok=True)
    target = args.output / "last.pt"
    if target.exists() and (not args.resume or args.resume.resolve() != target.resolve()):
        raise FileExistsError(f"{target} already exists. Choose a new output directory or use --resume.")

    torch.manual_seed(args.seed)
    random = torch.Generator().manual_seed(args.seed)
    checkpoint_path = args.resume or args.initialize
    old = checkpoint_read(checkpoint_path) if checkpoint_path else None
    if old and (old["config"] != asdict(config) or old["tokenizer_sha256"] != corpus.meta["tokenizer_sha256"]):
        raise ValueError("Checkpoint profile or tokenizer does not match the corpus")
    completed = int(old["step"]) if args.resume else 0
    if args.resume and (old["mode"] != corpus.meta["mode"] or old["context"] != corpus.context):
        raise ValueError("Use --initialize to start a different training stage")
    if args.steps <= completed:
        raise ValueError(f"Set --steps larger than the saved step ({completed})")
    if args.profile in ("1b", "300m") and corpus.meta["mode"] == "chat" and not old:
        raise ValueError("Initialize chat training from a pretrained checkpoint")
    if not 0 <= args.warmup < 1:
        raise ValueError("Warmup must be between 0 and 1")

    bf16 = device.type == "cuda" and torch.cuda.is_bf16_supported()
    with torch.device(device):
        model = Synapse(config)
    model.gradient_checkpointing = device.type == "cuda" and not args.no_checkpointing
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, betas=(0.9, 0.95),
                                  weight_decay=args.weight_decay, foreach=False)
    if old:
        model.load_state_dict(old["model"])
    if args.resume:
        optimizer.load_state_dict(old["optimizer"])
        random.set_state(old["random"])
        for group in optimizer.param_groups:
            group["lr"] = args.learning_rate
            group["weight_decay"] = args.weight_decay
    del old

    warmup = min(args.steps, max(1, round(args.steps * args.warmup))) if args.warmup else None
    if validation and args.measure_initial:
        print(f"Initial validation loss {validation_loss(model, validation, device, bf16):.4f}", flush=True)

    for index in range(completed, args.steps):
        if warmup is not None:
            factor = learning_rate_factor(index + 1, args.steps, warmup)
            for group in optimizer.param_groups:
                group["lr"] = args.learning_rate * factor
        optimizer.zero_grad(set_to_none=True)
        running = 0.0
        for _ in range(args.accumulate):
            inputs, targets = corpus.batch(args.batch_size, random, device)
            with torch.autocast(device.type, dtype=torch.bfloat16, enabled=bf16):
                loss = training_loss(model, inputs, targets)
            loss_value = float(loss.detach())
            if not math.isfinite(loss_value):
                raise ValueError("Training loss is not finite. Check the corpus and learning rate.")
            (loss / args.accumulate).backward()
            running += loss_value / args.accumulate
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        step = index + 1
        if step == 1 or step % 10 == 0 or step == args.steps:
            print(f"Step {step}/{args.steps} · loss {running:.4f}", flush=True)
        if step % args.save_every == 0 or step == args.steps:
            if validation:
                score = validation_loss(model, validation, device, bf16)
                print(f"Validation loss {score:.4f}", flush=True)
            checkpoint_save(target, {
                "version": 1, "config": asdict(config), "mode": corpus.meta["mode"],
                "context": corpus.context, "tokenizer_sha256": corpus.meta["tokenizer_sha256"],
                "step": step, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
                "random": random.get_state(),
            })
    print(f"Checkpoint: {target}")


@torch.inference_mode()
def chat(args):
    if not getattr(args, "raw", False):
        answer = exact_answer(args.question)
        if answer is not None:
            print(answer)
            return
    device = choose_device(args.device)
    tokenizer = load_tokenizer(args.tokenizer)
    state = checkpoint_read(args.checkpoint)
    if state["mode"] != "chat":
        raise ValueError("Train the chat stage before using this command")
    if state["tokenizer_sha256"] != tokenizer_hash(args.tokenizer):
        raise ValueError("Tokenizer does not match the checkpoint")
    config = Config(**state["config"])
    messages = [{"role": "user", "content": args.question}]
    if args.system:
        messages.insert(0, {"role": "system", "content": args.system})
    prompt, _ = chat_tokens(tokenizer, messages, reply=True)
    if len(prompt) + args.max_tokens > min(config.context, state["context"]):
        raise ValueError("Prompt and output exceed the trained context. Shorten the input or lower --max-tokens.")
    with torch.device("meta"):
        model = Synapse(config)
    model.load_state_dict(state["model"], assign=True)
    del state
    dtype = torch.bfloat16 if device.type == "cuda" and torch.cuda.is_bf16_supported() else torch.float32
    model = model.to(device=device, dtype=dtype).eval()
    tokens = torch.tensor([prompt], device=device)
    cache = None
    generated = []
    blocked = [index for index in range(len(SPECIAL)) if index != END]
    vocabulary = tokenizer.get_vocab_size()
    for _ in range(args.max_tokens):
        out, cache = model(tokens, cache=cache, use_cache=True, last_only=True)
        logits = out[0, 0, :vocabulary].float()
        logits[blocked] = -torch.inf
        if args.temperature == 0:
            token = int(logits.argmax())
        else:
            values, indices = logits.topk(min(args.top_k, vocabulary - len(blocked)))
            chosen = torch.multinomial((values / args.temperature).softmax(dim=-1), 1)
            token = int(indices[chosen].item())
        if token == END:
            break
        generated.append(token)
        tokens = torch.tensor([[token]], device=device)
    print(tokenizer.decode(generated, skip_special_tokens=True))


def positive(value):
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return parsed


def decimal(value):
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0:
        raise argparse.ArgumentTypeError("expected a finite nonnegative number")
    return parsed


def main():
    parser = argparse.ArgumentParser(description="Train or run the standalone Synapse model")
    commands = parser.add_subparsers(dest="command", required=True)
    count = commands.add_parser("count", help="count parameters without allocating model weights")
    count.add_argument("--profile", choices=PROFILES, default="1b")
    tok = commands.add_parser("tokenizer", help="train byte-level BPE on local JSONL files")
    tok.add_argument("--data", type=Path, nargs="+", required=True)
    tok.add_argument("--output", type=Path, required=True)
    tok.add_argument("--vocabulary", type=positive, default=32768)
    pack = commands.add_parser("prepare", help="prepare a memory-mapped training corpus")
    pack.add_argument("--data", type=Path, nargs="+", required=True)
    pack.add_argument("--tokenizer", type=Path, required=True)
    pack.add_argument("--output", type=Path, required=True)
    pack.add_argument("--context", type=positive, default=2048)
    pack.add_argument("--mode", choices=("text", "chat"), required=True)
    training = commands.add_parser("train", help="pretrain or instruction-tune a model")
    training.add_argument("--profile", choices=PROFILES, default="1b")
    training.add_argument("--corpus", type=Path, required=True)
    training.add_argument("--validation", type=Path)
    training.add_argument("--output", type=Path, required=True)
    training.add_argument("--steps", type=positive, required=True)
    training.add_argument("--batch-size", type=positive, default=1)
    training.add_argument("--accumulate", type=positive, default=8)
    training.add_argument("--save-every", type=positive, default=1000)
    training.add_argument("--learning-rate", type=decimal, default=0.0003)
    training.add_argument("--warmup", type=decimal, default=0)
    training.add_argument("--weight-decay", type=decimal, default=0.01)
    training.add_argument("--threads", type=positive)
    training.add_argument("--measure-initial", action="store_true")
    training.add_argument("--seed", type=int, default=42)
    training.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    training.add_argument("--allow-cpu", action="store_true")
    training.add_argument("--no-checkpointing", action="store_true")
    starting = training.add_mutually_exclusive_group()
    starting.add_argument("--resume", type=Path)
    starting.add_argument("--initialize", type=Path)
    inference = commands.add_parser("chat", help="generate a reply using a trained chat checkpoint")
    inference.add_argument("--checkpoint", type=Path, required=True)
    inference.add_argument("--tokenizer", type=Path, required=True)
    inference.add_argument("--question", required=True)
    inference.add_argument("--system")
    inference.add_argument("--max-tokens", type=positive, default=256)
    inference.add_argument("--temperature", type=decimal, default=0.7)
    inference.add_argument("--top-k", type=positive, default=40)
    inference.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    inference.add_argument("--raw", action="store_true", help="use only model weights, without local reference tools")
    args = parser.parse_args()
    try:
        if args.command == "count":
            with torch.device("meta"):
                model = Synapse(PROFILES[args.profile])
            print(f"{sum(parameter.numel() for parameter in model.parameters()):,} parameters")
        elif args.command == "tokenizer":
            train_tokenizer(args.data, args.output, args.vocabulary)
        elif args.command == "prepare":
            prepare(args.data, args.tokenizer, args.output, args.context, args.mode)
        elif args.command == "train":
            if args.threads:
                torch.set_num_threads(args.threads)
            train(args)
        else:
            chat(args)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Synapse: {error}\n")


if __name__ == "__main__":
    main()
