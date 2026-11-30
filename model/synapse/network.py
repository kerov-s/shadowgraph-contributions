from dataclasses import dataclass

import torch
from torch import nn
from torch.nn import functional as F
from torch.utils.checkpoint import checkpoint


@dataclass(frozen=True)
class Config:
    vocabulary: int
    width: int
    layers: int
    heads: int
    kv_heads: int
    feedforward: int
    context: int

    @property
    def head_width(self):
        return self.width // self.heads

    def __post_init__(self):
        if min(self.vocabulary, self.width, self.layers, self.heads, self.kv_heads,
               self.feedforward, self.context) < 1:
            raise ValueError("Model dimensions must be positive")
        if self.width % self.heads or self.head_width % 2 or self.heads % self.kv_heads:
            raise ValueError("Invalid attention head dimensions")


PROFILES = {
    "120b": Config(65536, 12288, 80, 96, 8, 31552, 2048),
    "1b": Config(32768, 1536, 24, 24, 4, 7424, 2048),
    "300m": Config(16384, 768, 30, 12, 4, 3456, 1024),
    "small": Config(16384, 768, 14, 12, 4, 2048, 1024),
    "tiny": Config(768, 96, 2, 4, 2, 256, 128),
}


def parameter_count(config):
    width = config.width
    kv_width = config.kv_heads * config.head_width
    attention = 2 * width * (width + kv_width)
    feedforward = 3 * width * config.feedforward
    return width * (config.vocabulary + 1) + config.layers * (attention + feedforward + 2 * width)


def rotary(x, cos, sin):
    left, right = x.chunk(2, dim=-1)
    return torch.cat((left * cos - right * sin, right * cos + left * sin), dim=-1)


class Attention(nn.Module):
    def __init__(self, config):
        super().__init__()
        self.config = config
        kv_width = config.kv_heads * config.head_width
        self.qkv = nn.Linear(config.width, config.width + 2 * kv_width, bias=False)
        self.output = nn.Linear(config.width, config.width, bias=False)

    def forward(self, x, cos, sin, past=None, use_cache=False):
        batch, length, width = x.shape
        config = self.config
        kv_width = config.kv_heads * config.head_width
        q, k, v = self.qkv(x).split((width, kv_width, kv_width), dim=-1)
        q = q.reshape(batch, length, config.heads, config.head_width).transpose(1, 2)
        k = k.reshape(batch, length, config.kv_heads, config.head_width).transpose(1, 2)
        v = v.reshape(batch, length, config.kv_heads, config.head_width).transpose(1, 2)
        q, k = rotary(q, cos, sin), rotary(k, cos, sin)
        mask = None
        if past is not None:
            k = torch.cat((past[0], k), dim=2)
            v = torch.cat((past[1], v), dim=2)
            if length > 1:
                keys = torch.arange(k.size(2), device=x.device)
                positions = torch.arange(length, device=x.device) + past[0].size(2)
                mask = keys[None, :] <= positions[:, None]
        cache = (k, v) if use_cache else None
        if config.heads != config.kv_heads:
            repeats = config.heads // config.kv_heads
            k = k.repeat_interleave(repeats, dim=1)
            v = v.repeat_interleave(repeats, dim=1)
        out = F.scaled_dot_product_attention(q, k, v, attn_mask=mask, is_causal=past is None)
        return self.output(out.transpose(1, 2).reshape(batch, length, width)), cache


class Block(nn.Module):
    def __init__(self, config):
        super().__init__()
        self.attention_norm = nn.RMSNorm(config.width, eps=1e-5)
        self.feedforward_norm = nn.RMSNorm(config.width, eps=1e-5)
        self.attention = Attention(config)
        self.up = nn.Linear(config.width, 2 * config.feedforward, bias=False)
        self.down = nn.Linear(config.feedforward, config.width, bias=False)

    def forward(self, x, cos, sin, past=None, use_cache=False):
        delta, cache = self.attention(self.attention_norm(x), cos, sin, past, use_cache)
        x = x + delta
        gate, up = self.up(self.feedforward_norm(x)).chunk(2, dim=-1)
        return x + self.down(F.silu(gate) * up), cache


class Synapse(nn.Module):
    def __init__(self, config):
        super().__init__()
        self.config = config
        self.embedding = nn.Embedding(config.vocabulary, config.width)
        self.blocks = nn.ModuleList(Block(config) for _ in range(config.layers))
        self.norm = nn.RMSNorm(config.width, eps=1e-5)
        self.gradient_checkpointing = False
        self.cast_embedding_to_compute = False
        self.reset_parameters()

    def reset_parameters(self):
        self.apply(self._initialize)
        residual_std = 0.02 / (2 * self.config.layers) ** 0.5
        for block in self.blocks:
            nn.init.normal_(block.down.weight, std=residual_std)
            nn.init.normal_(block.attention.output.weight, std=residual_std)

    @staticmethod
    def _initialize(module):
        if isinstance(module, (nn.Linear, nn.Embedding)):
            nn.init.normal_(module.weight, std=0.02)
        elif isinstance(module, nn.RMSNorm):
            nn.init.ones_(module.weight)

    def forward(self, tokens, *, cache=None, use_cache=False, last_only=False, logits_mask=None, vocab_size=None):
        length = tokens.size(1)
        start = cache[0][0].size(2) if cache is not None else 0
        if not length or start + length > self.config.context:
            raise ValueError("Input is empty or exceeds the model context")
        x = self.embedding(tokens)
        rotary_width = self.config.head_width
        positions = torch.arange(start, start + length, device=x.device, dtype=torch.float32)
        frequencies = 10000 ** (-torch.arange(0, rotary_width, 2, device=x.device,
                                               dtype=torch.float32) / rotary_width)
        angles = torch.outer(positions, frequencies)
        # Match the projection dtype under autocast before rotating Q and K.
        dtype = torch.get_autocast_dtype(x.device.type) if torch.is_autocast_enabled(x.device.type) else x.dtype
        if self.cast_embedding_to_compute and x.dtype != dtype:
            x = x.to(dtype)
        cos, sin = angles.cos().to(dtype), angles.sin().to(dtype)
        next_cache = []
        for index, block in enumerate(self.blocks):
            past = cache[index] if cache is not None else None
            if self.training and self.gradient_checkpointing:
                x, state = checkpoint(block, x, cos, sin, use_reentrant=False)
            else:
                x, state = block(x, cos, sin, past, use_cache)
            if use_cache:
                next_cache.append(state)
        if last_only:
            x = x[:, -1:]
        if logits_mask is not None:
            x = x[logits_mask]
        return F.linear(self.norm(x), self.embedding.weight[:vocab_size]), next_cache if use_cache else None
