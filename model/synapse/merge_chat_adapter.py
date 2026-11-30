"""Convert a trained chat adapter and its expanded small base into a local chat checkpoint."""

import argparse
from pathlib import Path

import torch

from run import checkpoint_read, checkpoint_save
from train_chat_cuda import checkpoint_hash


def merge(base_path, adapter_path, output):
    protected = {base_path.resolve(), adapter_path.resolve()}
    if output.resolve() in protected or output.exists():
        raise FileExistsError("Choose a new output filename")
    base = checkpoint_read(base_path)
    adapter = checkpoint_read(adapter_path)
    if adapter.get("kind") != "synapse-chat-lora" or adapter.get("step",0) < 1:
        raise ValueError("Expected a trained Synapse chat adapter")
    metadata = adapter["metadata"]
    if metadata["baseSha256"] != checkpoint_hash(base_path) or metadata["tokenizerSha256"] != base["tokenizer_sha256"]:
        raise ValueError("The adapter requires a different base")
    weights = base["model"]
    parameters = adapter["adapter"]
    prefixes = {key.removesuffix(".reduce") for key in parameters if key.endswith(".reduce")}
    low_rank = {prefix+"."+kind for prefix in prefixes for kind in ("reduce","expand")}
    dense = parameters.keys() - low_rank
    if not low_rank.issubset(parameters) or (dense and not metadata.get("trainAddedLayers")) or not dense.issubset(weights):
        raise ValueError("The adapter tensors are incomplete")
    with torch.no_grad():
        for name in sorted(dense):
            if weights[name].shape != parameters[name].shape:
                raise ValueError("The trained tensor shape differs from its base")
            weights[name].copy_(parameters[name])
        for prefix in sorted(prefixes):
            weight = weights[prefix+".weight"]
            update = parameters[prefix+".expand"] @ parameters[prefix+".reduce"]
            weight.add_(update.to(weight.dtype),alpha=2.0)
    output.parent.mkdir(parents=True,exist_ok=True)
    checkpoint_save(output,{"version":1,"kind":"merged-synapse-chat","config":base["config"],"model":weights,
                             "mode":"chat","context":metadata["context"],"step":adapter["step"],
                             "tokenizer_sha256":metadata["tokenizerSha256"]})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for argument in ("base","adapter","output"):
        parser.add_argument("--"+argument,type=Path,required=True)
    args=parser.parse_args()
    merge(args.base,args.adapter,args.output)
