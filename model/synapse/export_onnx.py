"""Export a trained Synapse model with dynamic tokens and a reusable KV cache."""

import argparse
import json
from pathlib import Path
import shutil
import tempfile

import numpy as np
import onnx
import onnxruntime as ort
import torch
from torch import nn
from onnxruntime.quantization import QuantFormat, QuantType, quantize_dynamic

from corpus import load_tokenizer, tokenizer_hash
from network import Config, Synapse
from run import checkpoint_read


class ExportNorm(nn.Module):
    def __init__(self, original):
        super().__init__()
        self.weight = original.weight
        self.eps = original.eps

    def forward(self, hidden):
        scale = torch.rsqrt(hidden.square().mean(dim=-1, keepdim=True) + self.eps)
        return hidden * scale * self.weight


class CachedDecoder(nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, tokens, *history):
        cache = list(zip(history[::2], history[1::2]))
        logits, updated = self.model(tokens, cache=cache, use_cache=True, last_only=True)
        return (logits, *(tensor for pair in updated for tensor in pair))


def export(checkpoint, tokenizer_path, output):
    state = checkpoint_read(checkpoint)
    if tokenizer_hash(tokenizer_path) != state["tokenizer_sha256"]:
        raise ValueError("Tokenizer and checkpoint do not match")
    tokenizer = load_tokenizer(tokenizer_path)
    config = Config(**state["config"])
    model = Synapse(config).eval()
    model.load_state_dict(state["model"])
    step = state["step"]
    del state
    model.norm = ExportNorm(model.norm)
    for block in model.blocks:
        block.attention_norm = ExportNorm(block.attention_norm)
        block.feedforward_norm = ExportNorm(block.feedforward_norm)
    decoder = CachedDecoder(model).eval()
    input_names = [f"past_{kind}_{index}" for index in range(config.layers) for kind in ("key", "value")]
    output_names = [f"present_{kind}_{index}" for index in range(config.layers) for kind in ("key", "value")]
    past = tuple(torch.zeros((1, config.kv_heads, 2, config.head_width)) for _ in input_names)
    tokens = torch.tensor([[1, 5, 2]], dtype=torch.int64)
    axis = {"tokens": {1: "token_count"}}
    axis.update({name: {2: "past_length"} for name in input_names})
    axis.update({name: {2: "present_length"} for name in output_names})
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temporary:
        fp32 = Path(temporary) / "fp32.onnx"
        quantized = Path(temporary) / "synapse.onnx"
        with torch.inference_mode():
            torch.onnx.export(decoder, (tokens, *past), fp32, input_names=["tokens", *input_names],
                              output_names=["logits", *output_names], dynamic_axes=axis,
                              opset_version=21, dynamo=False)
        try:
            from onnxruntime.quantization.matmul_nbits_quantizer import DefaultWeightOnlyQuantConfig, MatMulNBitsQuantizer
            options = DefaultWeightOnlyQuantConfig(block_size=32, is_symmetric=False, quant_format=QuantFormat.QOperator,
                                                   op_types_to_quantize=("MatMul", "Gather"),
                                                   quant_axes=(("MatMul", 0), ("Gather", 1)))
            quantizer = MatMulNBitsQuantizer(onnx.load(fp32), algo_config=options)
            quantizer.process()
            quantizer.model.save_model_to_file(str(quantized))
            encoding = "INT4 weight-only"
        except ImportError:
            quantize_dynamic(str(fp32), str(quantized), weight_type=QuantType.QInt8, op_types_to_quantize=["MatMul", "Gather"])
            encoding = "INT8"
        onnx.checker.check_model(str(quantized))
        settings = ort.SessionOptions()
        settings.intra_op_num_threads = 4
        session = ort.InferenceSession(str(quantized), sess_options=settings, providers=["CPUExecutionProvider"])
        empty = np.zeros((1, config.kv_heads, 0, config.head_width), dtype=np.float32)
        first = session.run(None, {"tokens": tokens.numpy(), **dict.fromkeys(input_names, empty)})
        next_tokens = np.array([[10]], dtype=np.int64)
        second = session.run(None, {"tokens": next_tokens, **dict(zip(input_names, first[1:]))})
        whole = session.run(None, {"tokens": np.concatenate((tokens.numpy(), next_tokens), axis=1),
                                   **dict.fromkeys(input_names, empty)})
        np.testing.assert_allclose(second[0], whole[0], atol=0.02, rtol=0.02)
        if not np.isfinite(second[0]).all():
            raise ValueError("Export produced nonfinite logits")
        del session
        shutil.move(quantized, output / "synapse.onnx")
    shutil.copyfile(tokenizer_path, output / "tokenizer.json")
    prompt = Path(__file__).with_name("board_prompt.txt").read_text(encoding="utf-8").strip()
    metadata = {
        "profile": "small", "step": step, "precision": encoding, "parameters": sum(p.numel() for p in model.parameters()),
        "tokenizerSize": tokenizer.get_vocab_size(), "context": config.context, "layers": config.layers,
        "kvHeads": config.kv_heads, "headWidth": config.head_width, "system": prompt,
    }
    (output / "model.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{encoding}, {metadata['parameters']:,} parameters, {step} steps, {(output / 'synapse.onnx').stat().st_size:,} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--tokenizer", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    export(args.checkpoint, args.tokenizer, args.output)
