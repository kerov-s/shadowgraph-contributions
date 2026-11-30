"""Build grouped train and validation splits for the Synapse 300M chat model."""

import argparse
import gzip
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

from corpus import chat_tokens, load_tokenizer, read_jsonl
from practice import make_record


TARGET = {
    "chat": (5166, 71), "code": (3690, 51), "rag": (2952, 41),
    "logic": (1476, 21), "boundaries": (1476, 21), "board": (3240, 45),
}
BOARD_TASKS = ("company", "income", "role", "date", "source", "missing", "partial", "status")
SOURCES = {
    "oasst": ("OpenAssistant Conversations", "Apache-2.0", "https://huggingface.co/datasets/OpenAssistant/oasst1"),
    "dolly": ("Databricks Dolly 15k", "CC-BY-SA-3.0", "https://huggingface.co/datasets/databricks/databricks-dolly-15k"),
    "code": ("CodeFeedback-Filtered-Instruction", "Apache-2.0", "https://huggingface.co/datasets/m-a-p/CodeFeedback-Filtered-Instruction"),
    "squad": ("Stanford SQuAD v2", "CC-BY-SA-4.0", "https://rajpurkar.github.io/SQuAD-explorer/"),
    "gsm8k": ("GSM8K", "MIT", "https://github.com/openai/grade-school-math"),
    "shadowgraph": ("Fictional SHADOWGRAPH boards", "Project-authored", "https://github.com/shadowgraph-ux/shadowgraph"),
    "synapse": ("Fictional Synapse context dialogues", "Project-authored", "https://github.com/shadowgraph-ux/shadowgraph"),
}
FILTER = re.compile(
    r"\b(?:pornography|exploit|ransomware|malware|phishing|payload|ddos|credential stuffing|keylogger|"
    r"bomb making|terrorism|methamphetamine|synthetic viruses|private key|apikey|access token)\b", re.I
)
PRIVATE = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:https?://)[^\s]+[?&](?:token|key|password)=", re.I)
CODE_LANGS = {"python": "Python", "javascript": "JavaScript", "typescript": "TypeScript",
              "sql": "SQL", "bash": "Bash", "shell": "Bash", "html": "HTML/CSS", "css": "HTML/CSS"}


def pair(question, answer, system=None):
    turns = [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
    return ([{"role": "system", "content": system}] + turns) if system else turns


def row(category, source, group, item, messages, **meta):
    return {"id": f"{source}/{item}", "category": category, "source": source,
            "group": f"{source}/{group}", "messages": messages, **meta}


def chat_rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        messages = {entry["message_id"]: entry for line in stream
                    if (entry := json.loads(line)).get("lang") in ("en", "ru") and not entry.get("deleted")}
    by_parent = defaultdict(list)
    for item in messages.values():
        by_parent[item.get("parent_id")].append(item)
    for root in by_parent[None]:
        chain = [root]
        while len(chain) < 6:
            current = chain[-1]
            role = "assistant" if current["role"] == "prompter" else "prompter"
            children = [child for child in by_parent[current["message_id"]]
                        if child["role"] == role and child["lang"] == root["lang"]]
            if not children:
                break
            chain.append(min(children, key=lambda child: (child.get("rank") if child.get("rank") is not None else 100,
                                                         child["message_id"])))
        for length in range(len(chain) - len(chain) % 2, 1, -2):
            turns = [{"role": "user" if m["role"] == "prompter" else "assistant",
                      "content": m["text"].strip()} for m in chain[:length]]
            yield row("chat", "oasst", root["message_id"], f"{root['message_id']}-{length}", turns,
                      language=root["lang"])


def code_rows(path):
    for item, where in read_jsonl([path]):
        lang = str(item.get("lang", "")).casefold().strip()
        query, answer = item.get("query"), item.get("answer")
        if lang not in CODE_LANGS or not isinstance(query, str) or not isinstance(answer, str):
            continue
        group = fingerprint(query)
        yield row("code", "code", group, where.rsplit(":", 1)[-1], pair(query.strip(), answer.strip()),
                  language=CODE_LANGS[lang])


def dolly_rows(path):
    for item, where in read_jsonl([path]):
        query = item["instruction"].strip()
        material = item.get("context","").strip()
        answer = item["response"].strip()
        text = query + ("\n\nContext:\n"+material if material else "")
        group = fingerprint(material or query)
        yield row("chat", "dolly", group, where.rsplit(":",1)[-1], pair(text,answer),language="en")


def squad_rows(path):
    system = "Answer using the supplied excerpt and give its source title. Say when the excerpt lacks evidence."
    for article in json.loads(path.read_text(encoding="utf-8"))["data"]:
        title = article["title"].replace("_", " ")
        for paragraph in article["paragraphs"]:
            excerpt = paragraph["context"]
            for item in paragraph["qas"]:
                answers = item["answers"]
                if answers:
                    answer = f"{answers[0]['text']} (Source: {title}.)"
                    category = "rag"
                else:
                    answer = f"The supplied excerpt does not contain the answer. Source checked: {title}."
                    category = "boundaries"
                question = f"Source: {title}\nExcerpt: {excerpt}\nQuestion: {item['question']}"
                yield row(category, "squad", article["title"], item["id"], pair(question, answer, system))


def logic_rows(path):
    for item, where in read_jsonl([path]):
        question, answer = item["question"], item["answer"].replace("#### ", "Answer: ")
        yield row("logic", "gsm8k", fingerprint(question), where.rsplit(":", 1)[-1], pair(question, answer))


def board_rows(limit):
    rng = random.Random(5192)
    from sft_board_cases import contextual_boards
    for i in range(limit):
        if i % 3 != 2:
            yield from contextual_boards(i, rng)
            continue
        example = make_record(rng,i+4000,BOARD_TASKS[i%len(BOARD_TASKS)],False)
        yield row("board", "shadowgraph", f"practice-{i}", f"practice-{i}", example["messages"])


def fingerprint(text):
    normalized = re.sub(r"[^\w]+", " ", text.casefold()).strip()
    return hashlib.sha256(normalized.encode()).hexdigest()


def choose(args):
    from sft_board_cases import PROBES, context_rows
    sources = args.sources
    candidates = (
        chat_rows(sources / "oasst.jsonl.gz"), dolly_rows(sources / "dolly.jsonl"), code_rows(sources / "code.jsonl"),
        squad_rows(sources / "squad.json"), logic_rows(sources / "gsm8k.jsonl"),
        board_rows(5100), context_rows(2100),
    )
    tokenizer = load_tokenizer(args.tokenizer)
    available = defaultdict(list)
    seen_prompts = {fingerprint(prompt) for pairs in PROBES.values() for prompt,_ in pairs}
    group_counts = Counter()
    for pool in candidates:
        for entry in pool:
            turns = entry["messages"]
            content = [turn["content"] for turn in turns]
            if (any(not value.strip() or len(value) > 2400 for value in content)
                    or entry["source"] in ("oasst", "dolly", "code") and any(FILTER.search(value) or PRIVATE.search(value) for value in content)):
                continue
            group=entry["group"]
            split="eval" if int(hashlib.sha256(group.encode()).hexdigest()[:8],16)%100<14 else "train"
            if entry["source"]=="squad" and group_counts[(group,entry["category"],split)]>=26:
                continue
            prompt=fingerprint("\n".join(turn["content"] for turn in turns if turn["role"]=="user"))
            all_prompt=fingerprint(turns[-2]["content"])
            if (prompt in seen_prompts or all_prompt in seen_prompts) and entry["source"] in ("oasst","dolly","code","gsm8k"):
                continue
            try:
                tokens, mask = chat_tokens(tokenizer, turns)
            except ValueError:
                continue
            if len(tokens)>args.context or sum(mask)<4:
                continue
            group_counts[(group,entry["category"],split)]+=1
            seen_prompts.update((prompt,all_prompt))
            available[split,entry["category"]].append(entry)
        print("Cumulative eligible:", {"/".join(key):len(values) for key,values in available.items()},flush=True)
    return available


def balanced(rows, count, category, rng):
    rng.shuffle(rows)
    if category == "chat":
        russian = [item for item in rows if item.get("language")=="ru"]
        preferred = [item for item in rows if item.get("language")=="en"]
        take_ru=min(len(russian),count//3)
        return russian[:take_ru]+preferred[:count-take_ru]
    if category == "code":
        by_language=defaultdict(list)
        for item in rows:
            by_language[item["language"]].append(item)
        reserved=[entry for language,entries in sorted(by_language.items()) for entry in entries[:max(1,count//10)]]
        used={item["id"] for item in reserved}
        return (reserved+[item for item in rows if item["id"] not in used])[:count]
    if category in ("rag","boundaries"):
        authored=[item for item in rows if item["source"]=="synapse"][:count//3]
        external=[item for item in rows if item["source"]=="squad"]
        return authored+external[:count-len(authored)]
    return rows[:count]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources",type=Path,required=True)
    parser.add_argument("--tokenizer",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--context",type=int,default=512)
    args=parser.parse_args()
    available=choose(args)
    rng=random.Random(741)
    splits={}
    for which,split in enumerate(("train","eval")):
        output=[]
        for category,counts in TARGET.items():
            rows=balanced(available[split,category],counts[which],category,rng)
            if len(rows)!=counts[which]:
                parser.error(f"{split} {category}: found {len(rows)} compatible examples; need {counts[which]}")
            output.extend(rows)
        rng.shuffle(output)
        splits[split]=output
    if {entry["group"] for entry in splits["train"]}&{entry["group"] for entry in splits["eval"]}:
        raise ValueError("A source group crossed the training and validation boundary")
    args.output.mkdir(parents=True,exist_ok=True)
    metadata={"sources":SOURCES,"context":args.context,"splits":{}}
    for split,rows in splits.items():
        path=args.output/("chat.jsonl" if split=="train" else "validation.jsonl")
        with path.open("x",encoding="utf-8") as stream:
            for entry in rows:
                stream.write(json.dumps(entry,ensure_ascii=False)+"\n")
        counts={"categories":dict(Counter(item["category"] for item in rows)),
                "sources":dict(Counter(item["source"] for item in rows)),
                "languages":dict(Counter(item.get("language","other") for item in rows))}
        print(split,counts)
        metadata["splits"][split]=counts
    (args.output/"manifest.json").write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
