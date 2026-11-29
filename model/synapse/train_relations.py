"""Train a compact relation and antecedent classifier for imported prose."""

import argparse
import json
from pathlib import Path
import re
import unicodedata

import torch
from torch import nn


KINDS = ("other", "учредитель", "работает в", "родственная связь", "получатель платежа")
WORDS = [
    ("увидел вывеску", "упомянул город", "пришёл на встречу", "написал о погоде", "посетил офис", "позвонил компании"),
    ("учредил фирму", "основал компанию", "является учредителем общества", "выступила соучредителем", "создала компанию", "основатель организации"),
    ("работает инженером", "работала в компании", "сотрудник фирмы", "трудоустроена в организации", "назначен сотрудником", "работал в отделе"),
    ("является сестрой", "был братом", "его родственник", "состоит в родстве", "называет его отцом", "является матерью"),
    ("перевёл деньги получателю", "оплатила счёт компании", "передал средства", "получил платёж", "перевела средства", "отправил денежный перевод"),
]
HOLDOUT = (
    ("посетил встречу", 0), ("Она учредила организацию", 1),
    ("Она работает в организации", 2), ("Он является братом", 3),
    ("Он перевёл деньги организации", 4),
)


def hash_feature(value):
    code = 2166136261
    for byte in value.encode("utf-8"):
        code = ((code ^ byte) * 16777619) & 0xFFFFFFFF
    return 1 + code % 16383


def features(text, antecedents):
    text = unicodedata.normalize("NFKC", text).lower().replace("ё", "е")
    terms = re.findall(r"[а-яa-z0-9]+", text)
    tokens = [f"antecedents:{min(2, antecedents)}", "prefix:" + (terms[0] if terms else "")]
    tokens.extend("w:" + word for word in terms)
    tokens.extend("p:" + word[:5] for word in terms)
    return [hash_feature(value) for value in tokens]


class Annotator(nn.Module):
    def __init__(self):
        super().__init__()
        self.embeddings = nn.Embedding(16384, 320, padding_idx=0)
        self.relation = nn.Linear(320, len(KINDS))
        self.antecedent = nn.Linear(320, 2)

    def forward(self, features):
        hidden = self.embeddings(features).sum(1) / features.ne(0).sum(1, keepdim=True)
        return self.relation(hidden), self.antecedent(hidden)


def batch(rows):
    encoded = [features(text, count) for text, count, _, _ in rows]
    width = max(map(len, encoded))
    return (torch.tensor([row + [0] * (width - len(row)) for row in encoded]),
            torch.tensor([row[2] for row in rows]), torch.tensor([row[3] for row in rows]))


def train(output):
    torch.manual_seed(42)
    torch.set_num_threads(4)
    samples = []
    for label, phrases in enumerate(WORDS):
        for phrase in phrases:
            for prefix in ("Он", "Она", "Человек", "Вчера"):
                for count in (0, 1, 2):
                    samples.append((prefix + " " + phrase, count, label, int(prefix in ("Он", "Она") and count == 1)))
    tokens, labels, antecedents = batch(samples)
    model = Annotator()
    optimizer = torch.optim.AdamW(model.parameters(), lr=.016)
    for _ in range(74):
        optimizer.zero_grad(set_to_none=True)
        relation, coreference = model(tokens)
        loss = nn.functional.cross_entropy(relation, labels) + nn.functional.cross_entropy(coreference, antecedents)
        loss.backward()
        optimizer.step()
    with torch.no_grad():
        checks = [(text, count, label, int(text.lower().startswith(("он ", "она ")) and count == 1))
                  for text, label in HOLDOUT for count in (0, 1, 2)]
        tokens, labels, antecedents = batch(checks)
        relation, coreference = model(tokens)
        relation_matches = int((relation.argmax(1) == labels).sum())
        antecedent_matches = int((coreference.argmax(1) == antecedents).sum())
        used = sorted({item for text, count, _, _ in samples for item in features(text, count)})
        # The browser can apply the linear heads directly to these projected token vectors.
        projected = torch.cat((model.relation.weight, model.antecedent.weight)) @ model.embeddings.weight[used].T
        params = sum(weight.numel() for weight in model.parameters())
        spec = {"labels": KINDS, "parameters": params, "bias": torch.cat((model.relation.bias, model.antecedent.bias)).tolist(),
                "features": {index: [round(value, 6) for value in projected[:, column].tolist()]
                             for column, index in enumerate(used)}}
        script = ("const synapseRelationModel=" + json.dumps(spec, ensure_ascii=False, separators=(",", ":"))
                  + ";\nif(typeof module==='object'&&module.exports)module.exports=synapseRelationModel;"
                    "else window.ShadowSynapseRelations=synapseRelationModel;\n")
        output.write_text(script, encoding="utf-8")
        print(json.dumps({"parameters": params, "training": len(samples), "tests": len(checks),
                          "relation": relation_matches, "coreference": antecedent_matches}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    train(parser.parse_args().output)
