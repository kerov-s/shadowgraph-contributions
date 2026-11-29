import hashlib
import json
import sys
import tempfile
from array import array
from pathlib import Path

from tokenizers import Tokenizer
from tokenizers.decoders import ByteLevel as ByteDecoder
from tokenizers.models import BPE
from tokenizers.pre_tokenizers import ByteLevel
from tokenizers.trainers import BpeTrainer


ROLES = ("system", "user", "assistant")
SPECIAL = ["<|pad|>", "<|bos|>", "<|end|>", "<|unk|>"] + [
    f"<|{role}|>" for role in ROLES
]
PAD, BOS, END, UNK = range(4)
ROLE_IDS = dict(zip(ROLES, range(4, 7)))


def read_jsonl(paths):
    for path in paths:
        with Path(path).open(encoding="utf-8-sig") as stream:
            for index, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                    if not isinstance(record, dict):
                        raise ValueError("expected a JSON object")
                    yield record, f"{path}:{index}"
                except ValueError as error:
                    raise ValueError(f"{path}:{index}: {error}") from error


def plain_text(record, where):
    text = record.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{where}: expected a nonempty text field")
    return text


def message_list(record, where):
    messages = record.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError(f"{where}: expected a nonempty messages array")
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in ROLES:
            raise ValueError(f"{where}: unknown message role")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError(f"{where}: message content is empty")
    roles = [message["role"] for message in messages]
    dialog = roles[1:] if roles[0] == "system" else roles
    expected = ["user", "assistant"] * (len(dialog) // 2)
    if not dialog or dialog != expected:
        raise ValueError(f"{where}: expected complete user/assistant pairs")
    return messages


def load_tokenizer(path):
    tokenizer = Tokenizer.from_file(str(path))
    if [tokenizer.token_to_id(token) for token in SPECIAL] != list(range(len(SPECIAL))):
        raise ValueError("Tokenizer does not use the Synapse special tokens")
    return tokenizer


def tokenizer_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tokenize(tokenizer, value):
    encoded = tokenizer.encode(value, add_special_tokens=False).ids
    if any(token < len(SPECIAL) for token in encoded):
        raise ValueError("Text contains a reserved token")
    return encoded


def train_tokenizer(data, output, vocabulary):
    if vocabulary < 256 + len(SPECIAL):
        raise ValueError("Vocabulary is too small for the byte alphabet")
    tokenizer = Tokenizer(BPE(unk_token=SPECIAL[UNK]))
    tokenizer.pre_tokenizer = ByteLevel(add_prefix_space=False)
    tokenizer.decoder = ByteDecoder()
    trainer = BpeTrainer(vocab_size=vocabulary, min_frequency=2,
                         initial_alphabet=ByteLevel.alphabet(), special_tokens=SPECIAL)

    def samples():
        for record, where in read_jsonl(data):
            if "text" in record:
                yield plain_text(record, where)
            else:
                for message in message_list(record, where):
                    yield message["content"]

    tokenizer.train_from_iterator(samples(), trainer)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        stream.write(tokenizer.to_str(pretty=True))
    print(f"Tokenizer vocabulary: {tokenizer.get_vocab_size()}")


def chat_tokens(tokenizer, messages, *, reply=False):
    tokens, mask = [BOS], bytearray([0])
    for message in messages:
        role = message["role"]
        content = tokenize(tokenizer, message["content"])
        tokens.extend([ROLE_IDS[role], *content, END])
        mask.extend([0] + [int(role == "assistant")] * (len(content) + 1))
    if reply:
        tokens.append(ROLE_IDS["assistant"])
        mask.append(0)
    return tokens, mask


def prepare(data, tokenizer_path, output, context, mode):
    if not 16 <= context <= 2048:
        raise ValueError("Context must be between 16 and 2048 tokens")
    if output.exists():
        raise FileExistsError(output)
    if sys.byteorder != "little" or array("i").itemsize != 4:
        raise ValueError("Preparing a corpus requires little-endian signed 32-bit integers")
    tokenizer = load_tokenizer(tokenizer_path)
    length = context + 1
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".synapse-") as staging:
        directory = Path(staging) / "corpus"
        directory.mkdir()
        rows = 0
        with (directory / "tokens.bin").open("wb") as ids, (directory / "targets.bin").open("wb") as targets:
            def write(tokens, mask):
                nonlocal rows
                padding = length - len(tokens)
                ids.write(array("i", tokens + [PAD] * padding).tobytes())
                targets.write(bytes(mask) + bytes(padding))
                rows += 1

            buffer = []
            for record, where in read_jsonl(data):
                try:
                    if mode == "chat":
                        tokens, mask = chat_tokens(tokenizer, message_list(record, where))
                        if len(tokens) > length:
                            raise ValueError("dialogue exceeds context, split it or increase --context")
                        write(tokens, mask)
                    else:
                        buffer.extend([BOS, *tokenize(tokenizer, plain_text(record, where)), END])
                        position = 0
                        while position + length <= len(buffer):
                            tokens = buffer[position:position + length]
                            write(tokens, bytearray([1]) * length)
                            position += context
                        if position:
                            buffer = buffer[position:]
                except ValueError as error:
                    raise ValueError(f"{where}: {error}") from error
            if mode == "text" and len(buffer) > 1:
                write(buffer, bytearray([1]) * len(buffer))
        if not rows:
            raise ValueError("The corpus does not contain a training example")
        meta = {"version": 1, "mode": mode, "rows": rows, "context": context,
                "vocabulary": tokenizer.get_vocab_size(), "tokenizer_sha256": tokenizer_hash(tokenizer_path)}
        (directory / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        directory.rename(output)
    print(f"Prepared {rows} rows of up to {context} tokens")
