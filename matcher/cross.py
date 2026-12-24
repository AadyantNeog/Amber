"""The second candidate model: a small pretrained text model that reads both elements together.

Its score is one more input to the trees. It starts from a public 22-million-parameter MiniLM
cross-encoder and is tuned to choose among a page's candidates, or none of them.
"""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from amber.dom import url_shape

BASE = "cross-encoder/ms-marco-MiniLM-L-6-v2"
WRONG = 7  # wrong candidates shown beside the right one in each training step


def describe(e: dict) -> str:
    parts = [e.get("role") or e.get("tag", ""), e.get("name") or "(no name)"]
    if e.get("href"):
        parts.append("to " + url_shape(e["href"])[:60])
    if e.get("heading"):
        parts.append("under " + e["heading"][:40])
    if e.get("neighbours"):
        parts.append("near " + e["neighbours"][:80])
    return " | ".join(parts)


class Reader:
    def __init__(self, folder: str | Path = BASE):
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.tokens = AutoTokenizer.from_pretrained(folder)
        self.model = AutoModelForSequenceClassification.from_pretrained(folder, num_labels=1).to(self.device)

    def _logits(self, pairs: list[tuple[str, str]]) -> torch.Tensor:
        batch = self.tokens([a for a, _ in pairs], [b for _, b in pairs], padding=True, truncation=True, max_length=112,
                            return_tensors="pt").to(self.device)
        return self.model(**batch).logits[:, 0].float()

    def train(self, examples: list[dict], epochs: int = 2, batch: int = 24, lr: float = 3e-5, seed: int = 0) -> Reader:
        rng = random.Random(seed)
        none = torch.nn.Parameter(torch.zeros((), device=self.device))  # the score of "it is not here"
        best = torch.optim.AdamW([*self.model.parameters(), none], lr=lr, weight_decay=0.01)
        steps = epochs * (len(examples) // batch)
        plan = torch.optim.lr_scheduler.OneCycleLR(best, lr, total_steps=steps + 1, pct_start=0.1)
        self.model.train()
        done, running = 0, 0.0
        for _ in range(epochs):
            rng.shuffle(examples)
            for at in range(0, len(examples) - batch + 1, batch):
                pairs, sizes, goals = [], [], []
                for e in examples[at:at + batch]:
                    wrong = [i for i in range(len(e["now"])) if i not in e["right"]]
                    # Half the wrong ones are the hardest: those sharing words with the recorded name.
                    words = set(e["was"].get("name", "").lower().split())
                    wrong.sort(key=lambda i: (-len(words & set(e["now"][i].get("name", "").lower().split())), rng.random()))
                    shown = wrong[:WRONG // 2 + 1] + rng.sample(wrong[WRONG // 2 + 1:], min(WRONG // 2, max(0, len(wrong) - WRONG // 2 - 1)))
                    if e["right"]:
                        shown.insert(0, rng.choice(e["right"]))
                    old = describe(e["was"])
                    pairs += [(old, describe(e["now"][i])) for i in shown]
                    sizes.append(len(shown))
                    goals.append(0 if e["right"] else len(shown))  # the right one is first; "none" is last
                with torch.autocast(self.device, dtype=torch.float16, enabled=self.device == "cuda"):
                    flat = self._logits(pairs)
                loss = sum(torch.nn.functional.cross_entropy(torch.cat([part, none[None]])[None], torch.tensor([goal], device=self.device))
                           for part, goal in zip(flat.split(sizes), goals)) / batch
                best.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self.model.parameters(), 1.0)
                best.step()
                plan.step()
                done, running = done + 1, running + loss.item()
                if done % 200 == 0:
                    print(f"    step {done} of {steps}, loss {running / 200:.3f}", flush=True)
                    running = 0.0
        return self

    @torch.no_grad()
    def __call__(self, was: dict, candidates: list[dict]) -> np.ndarray:
        return self.many([(was, candidates)])[0]

    @torch.no_grad()
    def many(self, asked: list[tuple[dict, list[dict]]], batch: int = 512) -> list[np.ndarray]:
        """Two columns per candidate: its score, and how far it is from the best of the others."""
        self.model.eval()
        pairs = [(describe(w), describe(c)) for w, some in asked for c in some]
        order = sorted(range(len(pairs)), key=lambda i: len(pairs[i][0]) + len(pairs[i][1]))
        flat = np.zeros(len(pairs), dtype=np.float32)
        for at in range(0, len(order), batch):
            part = order[at:at + batch]
            with torch.autocast(self.device, dtype=torch.float16, enabled=self.device == "cuda"):
                flat[part] = self._logits([pairs[i] for i in part]).cpu().numpy()
        out, at = [], 0
        for _, some in asked:
            s = flat[at:at + len(some)]
            at += len(some)
            top = np.sort(s)[::-1]
            other = np.where(s == top[0], top[1] if len(top) > 1 else top[0] - 10, top[0])
            out.append(np.column_stack([s, s - other]))
        return out

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.model.half().save_pretrained(folder)
        self.model.float()
        self.tokens.save_pretrained(folder)
