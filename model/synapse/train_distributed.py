import argparse
import json
import os
import shutil
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import torch
import torch.distributed as dist
import torch.distributed.checkpoint as dcp
from torch.distributed.algorithms._checkpoint.checkpoint_wrapper import checkpoint_wrapper
from torch.distributed.checkpoint.state_dict import (
    get_model_state_dict,
    get_state_dict,
    set_model_state_dict,
    set_state_dict,
)
from torch.distributed.device_mesh import init_device_mesh
from torch.distributed.fsdp import MixedPrecisionPolicy, fully_shard
from torch.nn import functional as F

from network import PROFILES, Synapse, parameter_count
from run import PackedCorpus, decimal, positive


def build_model(config, device, world, seed):
    torch.manual_seed(seed)
    with torch.device("meta"):
        model = Synapse(config)
    mesh = init_device_mesh("cuda", (world,))
    precision = MixedPrecisionPolicy(param_dtype=torch.bfloat16, reduce_dtype=torch.float32)
    for index, block in enumerate(model.blocks):
        wrapped = checkpoint_wrapper(block)
        fully_shard(wrapped, mesh=mesh, mp_policy=precision)
        model.blocks[index] = wrapped
    fully_shard(model, mesh=mesh, mp_policy=precision)
    model.to_empty(device=device)
    model.reset_parameters()
    return model


def loss_sum(model, inputs, targets):
    logits, _ = model(inputs)
    return F.cross_entropy(logits.float().flatten(0, 1), targets.flatten(),
                           ignore_index=-100, reduction="sum")


def batches_token_count(batches, device):
    count = sum((targets != -100).sum() for _, targets in batches)
    dist.all_reduce(count)
    return count.to(device=device, dtype=torch.float32)


@torch.no_grad()
def evaluate(model, corpus, rank, device):
    model.eval()
    generator = torch.Generator().manual_seed(1701 + rank)
    batches = [corpus.batch(1, generator, device) for _ in range(4)]
    total = sum(loss_sum(model, inputs, targets) for inputs, targets in batches)
    dist.all_reduce(total)
    average = float(total / batches_token_count(batches, device))
    model.train()
    return average


def load_checkpoint(path, model, optimizer, resume):
    if resume:
        weights, adam = get_state_dict(model, optimizer)
        state = {"model": weights, "optimizer": adam}
        dcp.load(state, checkpoint_id=path)
        set_state_dict(model, optimizer, model_state_dict=state["model"],
                       optim_state_dict=state["optimizer"])
    else:
        state = {"model": get_model_state_dict(model)}
        dcp.load(state, checkpoint_id=path)
        set_model_state_dict(model, state["model"])


def save_checkpoint(directory, model, optimizer, metadata, step, rank, size):
    target = directory / f"step-{step:08d}"
    if target.exists():
        raise FileExistsError(f"Checkpoint already exists: {target}")
    if shutil.disk_usage(directory).free < size:
        raise ValueError(f"Writing a checkpoint requires at least {size / 10**9:,.0f} GB free")
    run_id = [uuid4().hex if rank == 0 else None]
    dist.broadcast_object_list(run_id)
    staging = directory / f".step-{step:08d}-{run_id[0]}.partial"
    weights, adam = get_state_dict(model, optimizer)
    dcp.save({"model": weights, "optimizer": adam}, checkpoint_id=staging)
    if rank == 0:
        (staging / "training.json").write_text(json.dumps(dict(metadata, step=step), indent=2),
                                               encoding="utf-8")
        staging.rename(target)
        print(f"Checkpoint: {target}", flush=True)
    dist.barrier()


def train(args, device):
    rank, world = dist.get_rank(), dist.get_world_size()
    config = PROFILES[args.profile]
    params = parameter_count(config)
    available = torch.tensor(torch.cuda.mem_get_info(device)[0], dtype=torch.int64, device=device)
    dist.all_reduce(available, op=dist.ReduceOp.MIN)
    if int(available) * world <= params * 16:
        raise ValueError(f"{args.profile} needs more than {params * 16 / 10**9:,.0f} GB of total "
                         "GPU memory for FP32 parameters, gradients and AdamW states")

    corpus = PackedCorpus(args.corpus)
    if corpus.context > config.context or corpus.meta["vocabulary"] > config.vocabulary:
        raise ValueError("The corpus context or vocabulary exceeds the model profile")
    validation = PackedCorpus(args.validation) if args.validation else None
    if validation and any(validation.meta[key] != corpus.meta[key]
                          for key in ("context", "mode", "tokenizer_sha256")):
        raise ValueError("Validation data must share context, mode and tokenizer")

    metadata = {"config": asdict(config), "corpus": corpus.meta, "seed": args.seed, "workers": world,
                "batch_size": args.batch_size, "accumulate": args.accumulate}
    source = args.resume or args.initialize
    previous = json.loads((source / "training.json").read_text(encoding="utf-8")) if source else None
    completed = 0
    if args.resume:
        if any(previous.get(key) != value for key, value in metadata.items()):
            raise ValueError("Resume with the same profile, corpus, seed, batch and worker count")
        completed = previous["step"]
    elif args.initialize:
        if (previous["config"] != metadata["config"] or previous["corpus"]["mode"] != "text"
                or corpus.meta["mode"] != "chat"
                or previous["corpus"]["tokenizer_sha256"] != corpus.meta["tokenizer_sha256"]):
            raise ValueError("Initialize chat from a text checkpoint using the same profile and tokenizer")
    elif corpus.meta["mode"] != "text":
        raise ValueError("Start from random weights on a text corpus before training on dialogue")
    if args.steps <= completed:
        raise ValueError(f"Set --steps larger than the saved step ({completed})")

    args.output.mkdir(parents=True, exist_ok=True)
    checkpoint_bytes = params * 12
    if shutil.disk_usage(args.output).free < checkpoint_bytes:
        raise ValueError(f"Checkpoint storage requires at least {checkpoint_bytes / 10**9:,.0f} GB free")
    model = build_model(config, device, world, args.seed)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate,
                                  betas=(0.9, 0.95), foreach=False)
    if source:
        load_checkpoint(source, model, optimizer, bool(args.resume))

    for step in range(completed + 1, args.steps + 1):
        optimizer.param_groups[0]["lr"] = args.learning_rate * min(1.0, step / args.warmup_steps)
        optimizer.zero_grad(set_to_none=True)
        generator = torch.Generator().manual_seed(args.seed + (step - 1) * world + rank)
        batches = [corpus.batch(args.batch_size, generator, device) for _ in range(args.accumulate)]
        tokens = batches_token_count(batches, device)
        total = torch.zeros((), device=device)
        for inputs, targets in batches:
            loss = loss_sum(model, inputs, targets)
            finite = torch.isfinite(loss).to(torch.int32)
            dist.all_reduce(finite, op=dist.ReduceOp.MIN)
            if not bool(finite):
                raise ValueError("Training loss is not finite")
            (loss * (world / tokens)).backward()
            total += loss.detach()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
        optimizer.step()
        if step == 1 or step % 10 == 0 or step == args.steps:
            dist.all_reduce(total)
            if rank == 0:
                print(f"Step {step}/{args.steps} · loss {float(total / tokens):.4f}", flush=True)
        if step % args.save_every == 0 or step == args.steps:
            if validation:
                score = evaluate(model, validation, rank, device)
                if rank == 0:
                    print(f"Validation loss {score:.4f}", flush=True)
            save_checkpoint(args.output, model, optimizer, metadata, step, rank, checkpoint_bytes)


def main():
    parser = argparse.ArgumentParser(description="Pretrain Synapse on a Linux CUDA cluster")
    parser.add_argument("--profile", choices=PROFILES, default="120b")
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--validation", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--steps", type=positive, required=True)
    parser.add_argument("--batch-size", type=positive, default=1)
    parser.add_argument("--accumulate", type=positive, default=1)
    parser.add_argument("--save-every", type=positive, default=1000)
    parser.add_argument("--warmup-steps", type=positive, default=1000)
    parser.add_argument("--learning-rate", type=decimal, default=0.00015)
    parser.add_argument("--seed", type=int, default=42)
    starting = parser.add_mutually_exclusive_group()
    starting.add_argument("--resume", type=Path)
    starting.add_argument("--initialize", type=Path)
    args = parser.parse_args()
    if not dist.is_nccl_available() or "LOCAL_RANK" not in os.environ:
        parser.error("Use torchrun on Linux with NVIDIA GPUs and the NCCL backend")
    device = torch.device("cuda", int(os.environ["LOCAL_RANK"]))
    torch.cuda.set_device(device)
    if not torch.cuda.is_bf16_supported(including_emulation=False):
        parser.error("The selected GPU must support native BF16")
    dist.init_process_group("nccl", device_id=device)
    try:
        train(args, device)
    finally:
        dist.destroy_process_group()


if __name__ == "__main__":
    main()
