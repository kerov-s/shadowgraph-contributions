"""Train separate Synapse 300M chat adapters over a frozen expanded small checkpoint."""

import argparse
import hashlib
import json
import math
import os
import random
import time
from dataclasses import asdict
from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F

from board_reader import small_layer_map
from chat_preferences import load_pairs, orpo_loss, target_log_probs
from corpus import END, SPECIAL, chat_tokens, load_tokenizer, message_list, read_jsonl, tokenizer_hash
from network import PROFILES, Synapse
from run import checkpoint_read, checkpoint_save, positive
from sft_board_cases import PROBES, probe_messages


class Adapter(nn.Module):
    def __init__(self, linear, rank):
        super().__init__()
        self.linear = linear
        device = linear.weight.device
        self.reduce = nn.Parameter(torch.empty(rank, linear.in_features, device=device, dtype=torch.float32))
        self.expand = nn.Parameter(torch.zeros(linear.out_features, rank, device=device, dtype=torch.float32))
        nn.init.kaiming_uniform_(self.reduce, a=math.sqrt(5))
        self.scale = 2.0

    def forward(self, x):
        return self.linear(x) + F.linear(F.linear(x, self.reduce), self.expand) * self.scale


def checkpoint_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_examples(path, tokenizer, context):
    examples, groups, unique = [], set(), set()
    for record, where in read_jsonl([path]):
        if record["id"] in unique:
            raise ValueError(f"{where}: duplicate example")
        turns = message_list(record, where)
        ids, mask = chat_tokens(tokenizer, turns)
        if len(ids) > context or not any(mask[1:]):
            raise ValueError(f"{where}: invalid context or target mask")
        examples.append((ids, mask))
        unique.add(record["id"])
        groups.add(record["group"])
    if not examples:
        raise ValueError(f"Empty training split: {path}")
    return examples, groups


def frozen_base(path, fingerprint, device, dtype, from_chat=False):
    state = checkpoint_read(path)
    config = PROFILES["300m"]
    expected = (state.get("kind") == "merged-synapse-chat" and state.get("step", 0) > 0) if from_chat else state.get("step") == 0
    if state["config"] != asdict(config) or not expected or "optimizer" in state:
        raise ValueError("Expected step 0 of expanded small, before any board-reader training")
    if state["tokenizer_sha256"] != fingerprint:
        raise ValueError("Base and tokenizer fingerprints differ")
    with torch.device("meta"):
        model = Synapse(config)
    model.load_state_dict(state["model"], assign=True)
    model.requires_grad_(False)
    return model.to(device=device, dtype=dtype)


def adapters(model, rank, train_added_layers=False):
    inherited = small_layer_map(model.config.layers, PROFILES["small"].layers)
    if train_added_layers:
        model.embedding.float().requires_grad_(True)
        model.norm.float().requires_grad_(True)
        model.cast_embedding_to_compute = True
    for index, block in enumerate(model.blocks):
        if train_added_layers and index not in inherited:
            block.float().requires_grad_(True)
            continue
        block.attention.qkv = Adapter(block.attention.qkv, rank)
        block.attention.output = Adapter(block.attention.output, rank)
        block.up = Adapter(block.up, rank)
        block.down = Adapter(block.down, rank)
    return {name: param for name, param in model.named_parameters() if param.requires_grad}


def schedule(step, total, warmup_fraction, peak=1e-4, minimum=1e-5):
    warmup = max(1, int(total * warmup_fraction))
    if step <= warmup:
        return peak * step / warmup
    progress = (step - warmup) / max(1,total-warmup)
    return minimum + (peak - minimum) * (1 + math.cos(math.pi * progress)) / 2


def collate(rows, device):
    width = max(len(ids) - 1 for ids,_ in rows)
    inputs = [ids[:-1] + [0] * (width + 1 - len(ids)) for ids,_ in rows]
    labels = [[token if active else -100 for token,active in zip(ids[1:], mask[1:])]
              + [-100] * (width + 1 - len(ids)) for ids,mask in rows]
    return torch.tensor(inputs,device=device),torch.tensor(labels,device=device)


def loss_sum(model, tokens, labels, vocab):
    supervised = labels != -100
    logits,_ = model(tokens, logits_mask=supervised, vocab_size=vocab)
    return F.cross_entropy(logits.float(), labels[supervised], ignore_index=-100, reduction="sum")


@torch.inference_mode()
def evaluate(model, examples, vocab, device, dtype, batch_size):
    model.eval()
    total_loss,target_count=0.0,0
    ordered=sorted(examples,key=lambda entry:len(entry[0]))
    for index in range(0,len(ordered),batch_size):
        rows=ordered[index:index+batch_size]
        x,y=collate(rows,device)
        with torch.autocast("cuda",dtype=dtype):
            total_loss+=float(loss_sum(model,x,y,vocab))
        target_count+=sum(sum(mask[1:]) for _,mask in rows)
    return total_loss/target_count


@torch.inference_mode()
def generate(model, tokenizer, prompt, device, dtype, max_tokens):
    ids,_=chat_tokens(tokenizer,probe_messages(prompt),reply=True)
    tokens=torch.tensor([ids],device=device)
    output,cache=[],None
    for _ in range(min(max_tokens,model.config.context-len(ids))):
        with torch.autocast("cuda",dtype=dtype):
            scores,cache=model(tokens,cache=cache,use_cache=True,last_only=True,vocab_size=tokenizer.get_vocab_size())
        next_scores=scores[0,0]
        for index in range(len(SPECIAL)):
            if index!=END:
                next_scores[index]=-torch.inf
        token=int(next_scores.argmax())
        if token==END:
            break
        output.append(token)
        tokens=torch.tensor([[token]],device=device)
    return tokenizer.decode(output,skip_special_tokens=True)


def probes(model,tokenizer,device,dtype,max_tokens):
    model.eval()
    return [{"category":category,"question":question,"reference":expected,
             "answer":generate(model,tokenizer,question,device,dtype,max_tokens)}
            for category,pairs in PROBES.items() for question,expected in pairs]


def write_json(path,value):
    tmp=path.with_suffix(path.suffix+".partial")
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    os.replace(tmp,path)


def epoch_batches(examples,batch_size,seed,epoch):
    order=list(range(len(examples)))
    rng=random.Random(seed+epoch)
    rng.shuffle(order)
    batches=[]
    window=batch_size*16
    for start in range(0,len(order),window):
        chunk=sorted(order[start:start+window],key=lambda index:len(examples[index][0]))
        batches.extend(chunk[i:i+batch_size] for i in range(0,len(chunk),batch_size))
    rng.shuffle(batches)
    return batches


def update(model, rows, vocab, device, dtype, train_params, optimizer, scaler, microbatch, preference_weight=None):
    count=len(rows) if preference_weight is not None else sum(sum(mask[1:]) for _,mask in rows)
    for _ in range(5):
        optimizer.zero_grad(set_to_none=True)
        running=torch.zeros((),device=device)
        for offset in range(0,len(rows),microbatch):
            batch=rows[offset:offset+microbatch]
            with torch.autocast("cuda",dtype=dtype):
                if preference_weight is None:
                    x,y=collate(batch,device)
                    loss=loss_sum(model,x,y,vocab)/count
                else:
                    positive,negative=zip(*batch)
                    pos=target_log_probs(model,*collate(positive,device),vocab)
                    neg=target_log_probs(model,*collate(negative,device),vocab)
                    loss=orpo_loss(pos,neg,preference_weight).sum()/count
            scaler.scale(loss).backward()
            running+=loss.detach()
        scaler.unscale_(optimizer)
        torch.nn.utils.clip_grad_norm_(train_params,1.0,error_if_nonfinite=not scaler.is_enabled())
        previous=scaler.get_scale()
        scaler.step(optimizer)
        scaler.update()
        if scaler.get_scale()>=previous:
            return float(running)
    raise FloatingPointError("Five attempts at the same batch overflowed")


def train(args):
    if not torch.cuda.is_available():
        raise ValueError("CUDA is not available to PyTorch. This command requires an NVIDIA GPU.")
    if args.batch_size%args.microbatch:
        raise ValueError("Effective batch must be divisible by the microbatch")
    if not 0 < args.minimum_lr <= args.peak_lr or (args.preferences and not args.from_chat) or not 0 < args.preference_weight <= 1:
        raise ValueError("Check the learning rates and use a merged chat checkpoint for preference training")
    device=torch.device("cuda")
    dtype=torch.bfloat16 if torch.cuda.is_bf16_supported(including_emulation=False) else torch.float16
    torch.manual_seed(args.seed)
    tokenizer=load_tokenizer(args.tokenizer)
    tokenizer_digest=tokenizer_hash(args.tokenizer)
    base_digest=checkpoint_hash(args.base)
    if args.base.resolve()==args.protected_board.resolve():
        raise ValueError("The board checkpoint and chat base must be separate")
    board_digest=checkpoint_hash(args.protected_board)
    train_rows,train_groups=load_examples(args.data/"chat.jsonl",tokenizer,args.context)
    eval_rows,eval_groups=load_examples(args.data/"validation.jsonl",tokenizer,args.context)
    if train_groups & eval_groups:
        raise ValueError("Source group overlap between training and evaluation")
    meta={"baseSha256":base_digest,"boardSha256":board_digest,"tokenizerSha256":tokenizer_digest,
          "trainSha256":checkpoint_hash(args.data/"chat.jsonl"),"evalSha256":checkpoint_hash(args.data/"validation.jsonl"),
          "trainRows":len(train_rows),"evalRows":len(eval_rows),"epochCount":args.epochs,"rank":args.rank,
          "batchSize":args.batch_size,"context":args.context,"seed":args.seed}
    if args.from_chat:
        meta["fromChat"]=True
    if args.peak_lr!=1e-4 or args.minimum_lr!=1e-5:
        meta.update(peakLR=args.peak_lr,minimumLR=args.minimum_lr)
    if args.train_added_layers:
        meta["trainAddedLayers"]=True
    if args.optimizer_8bit:
        meta["optimizer8bit"]=True
    paired=args.preferences is not None
    if paired:
        train_rows=load_pairs(args.preferences,tokenizer,args.context,eval_groups)
        meta.update(trainRows=len(train_rows),preferencesSha256=checkpoint_hash(args.preferences),preferenceWeight=args.preference_weight)
    model=frozen_base(args.base,tokenizer_digest,device,dtype,from_chat=args.from_chat)
    params=adapters(model,args.rank,args.train_added_layers)
    model.gradient_checkpointing=True
    train_params=list(params.values())
    if args.optimizer_8bit:
        from bitsandbytes.optim import AdamW8bit
        optimizer=AdamW8bit(train_params,lr=args.peak_lr,betas=(.9,.95),weight_decay=.05)
    else:
        optimizer=torch.optim.AdamW(train_params,lr=args.peak_lr,betas=(.9,.95),weight_decay=.05,foreach=False)
    scaler=torch.amp.GradScaler("cuda",enabled=dtype==torch.float16,init_scale=256)
    args.output.mkdir(parents=True,exist_ok=True)
    latest=args.output/"last.pt"
    history=[]
    best=float("inf")
    step=0
    n_batches=math.ceil(len(train_rows)/args.batch_size)
    total=n_batches*args.epochs
    start=time.perf_counter()
    def state():
        return {"version":1,"kind":"synapse-chat-lora","metadata":meta,"step":step,"best":best,
                "adapter":{name:param.detach().cpu() for name,param in params.items()},"history":history}

    def save_latest():
        checkpoint_save(latest,{**state(),"optimizer":optimizer.state_dict(),"scaler":scaler.state_dict()})

    def measure():
        nonlocal best
        score=evaluate(model,eval_rows,tokenizer.get_vocab_size(),device,dtype,args.microbatch)
        record={"step":step,"evalLoss":score}
        history.append(record)
        write_json(args.output/"eval-loss.json",history)
        print(json.dumps({"phase":"validation",**record},ensure_ascii=False),flush=True)
        if step>0 and score<best:
            best=score
            checkpoint_save(args.output/"best.pt",state())
        save_latest()
        result=probes(model,tokenizer,device,dtype,args.generation_tokens)
        write_json(args.output/f"generations-{step:05}.json",result)

    if args.resume:
        saved=checkpoint_read(latest)
        if saved["metadata"]!=meta:
            raise ValueError("The training plan differs from the saved run")
        with torch.no_grad():
            for name,param in params.items():
                param.copy_(saved["adapter"][name])
        optimizer.load_state_dict(saved["optimizer"])
        scaler.load_state_dict(saved["scaler"])
        history,best,step=saved["history"],saved["best"],saved["step"]
        del saved
    elif latest.exists():
        raise FileExistsError("Use --resume or a new output folder")
    else:
        initial={"phase":"baseline","gpu":torch.cuda.get_device_name(),"dtype":str(dtype),
                 "total":total,"trainable":sum(param.numel() for param in train_params),
                 "vocabulary":tokenizer.get_vocab_size(),**meta}
        write_json(args.output/"progress.json",initial)
        print(json.dumps(initial,ensure_ascii=False),flush=True)
        measure()

    if history and history[-1]["step"]==step and not (args.output/f"generations-{step:05}.json").exists():
        write_json(args.output/f"generations-{step:05}.json",probes(model,tokenizer,device,dtype,args.generation_tokens))
    initial_step=step
    ordering=[(max(first[0],second[0],key=len),None) for first,second in train_rows] if paired else train_rows
    for epoch in range(step//n_batches,args.epochs):
        for index in epoch_batches(ordering,args.batch_size,args.seed,epoch)[step%n_batches:]:
            model.train()
            rate=schedule(step+1,total,args.warmup,args.peak_lr,args.minimum_lr)
            optimizer.param_groups[0]["lr"]=rate
            loss=update(model,[train_rows[i] for i in index],tokenizer.get_vocab_size(),device,dtype,
                        train_params,optimizer,scaler,args.microbatch,args.preference_weight if paired else None)
            step+=1
            if step<=initial_step+2 or step%10==0 or step==total:
                progress={"phase":"training" if step<total else "final-validation","step":step,
                          "total":total,"epoch":epoch+1,"loss":loss,"lr":rate,
                          "secondsPerStep":(time.perf_counter()-start)/(step-initial_step),
                          "gpuPeakMiB":round(torch.cuda.max_memory_allocated()/2**20)}
                write_json(args.output/"progress.json",progress)
                print(json.dumps(progress,ensure_ascii=False),flush=True)
            if step<=initial_step+1 or step%args.save_every==0:
                save_latest()
            if step==args.first_eval or step%args.evaluate_every==0 or step==total:
                measure()
        save_latest()
    if checkpoint_hash(args.protected_board)!=board_digest:
        raise ValueError("The board release checkpoint changed during training")
    write_json(args.output/"progress.json",{"phase":"complete","step":step,"total":total,"bestEvalLoss":best})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("base","protected-board","tokenizer","data","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--epochs",type=int,choices=(1,2,3),default=2)
    parser.add_argument("--batch-size",type=int,choices=(32,64),default=32)
    parser.add_argument("--microbatch",type=positive,default=1)
    parser.add_argument("--context",type=positive,default=512)
    parser.add_argument("--rank",type=positive,default=8)
    parser.add_argument("--warmup",type=float,choices=(.03,.04,.05),default=.04)
    parser.add_argument("--first-eval",type=positive,default=10)
    parser.add_argument("--evaluate-every",type=positive,default=125)
    parser.add_argument("--save-every",type=positive,default=20)
    parser.add_argument("--generation-tokens",type=positive,default=72)
    parser.add_argument("--seed",type=int,default=741)
    parser.add_argument("--from-chat",action="store_true")
    parser.add_argument("--peak-lr",type=float,default=1e-4)
    parser.add_argument("--minimum-lr",type=float,default=1e-5)
    parser.add_argument("--preferences",type=Path)
    parser.add_argument("--preference-weight",type=float,default=.1)
    parser.add_argument("--train-added-layers",action="store_true")
    parser.add_argument("--optimizer-8bit",action="store_true")
    parser.add_argument("--resume",action="store_true")
    train(parser.parse_args())
