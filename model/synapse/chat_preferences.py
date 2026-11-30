"""Assistant-only ORPO objective and strictly paired dialogue loading."""

import torch
from torch.nn import functional as F

from corpus import chat_tokens, message_list, read_jsonl


def load_pairs(path, tokenizer, context, groups_to_exclude):
    pairs, seen = [], set()
    for entry, where in read_jsonl([path]):
        key, group = entry["id"], entry["group"]
        if key in seen or group in groups_to_exclude:
            raise ValueError(f"{where}: repeated pair or overlap with validation")
        turns = message_list(entry, where)
        alternative = entry.get("rejected")
        if not isinstance(alternative, str) or not alternative.strip() or alternative.strip() == turns[-1]["content"].strip():
            raise ValueError(f"{where}: expected distinct positive and negative answers")
        rejected_turns = [*turns[:-1], {"role": "assistant", "content": alternative}]
        chosen, rejected = (chat_tokens(tokenizer, messages) for messages in (turns, rejected_turns))
        prefix, _ = chat_tokens(tokenizer, turns[:-1], reply=True)
        for _, mask in (chosen, rejected):
            mask[:len(prefix)] = bytes(len(prefix))
        if chosen[0] == rejected[0] or any(len(ids) > context or not any(mask[1:]) for ids, mask in (chosen, rejected)):
            raise ValueError(f"{where}: invalid or indistinguishable tokenized pair")
        pairs.append((chosen, rejected))
        seen.add(key)
    if not pairs:
        raise ValueError("The preference corpus is empty")
    return pairs


def target_log_probs(model, tokens, labels, vocabulary):
    targets = labels.ne(-100)
    logits, _ = model(tokens, logits_mask=targets, vocab_size=vocabulary)
    losses = F.cross_entropy(logits.float(), labels[targets], reduction="none")
    per_example = losses.new_zeros(labels.shape[0]).scatter_add(0, targets.nonzero(as_tuple=True)[0], losses)
    return -per_example / targets.sum(dim=1)


def log_odds(log_prob):
    log_prob = log_prob.clamp(max=-1e-6)
    return log_prob - torch.log(-torch.expm1(log_prob))


def orpo_loss(chosen, rejected, weight):
    return -chosen + weight * F.softplus(log_odds(rejected) - log_odds(chosen))
