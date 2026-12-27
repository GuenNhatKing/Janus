from __future__ import annotations

import json
import re
import unicodedata
import zlib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn

from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage

PAD_ID = 0
UNK_ID = 1

_URL_RE = re.compile(r"https?://\S+|www\.\S+")
_TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)
_REPEAT_RE = re.compile(r"([^\W\d_])\1{2,}")


def normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFC", str(text)).lower()
    normalized = _URL_RE.sub(" urltoken ", normalized)
    return _REPEAT_RE.sub(r"\1\1", normalized)


def tokenize_text(text: str) -> list[str]:
    return _TOKEN_RE.findall(normalize_text(text))


class Vocab:
    def __init__(self, itos: Sequence[str]) -> None:
        self.itos: list[str] = list(itos)
        self.stoi: dict[str, int] = {
            token: idx for idx, token in enumerate(self.itos)
        }

    def __len__(self) -> int:
        return len(self.itos)

    def encode(self, tokens: Sequence[str]) -> list[int]:
        return [self.stoi.get(token, UNK_ID) for token in tokens]


class NgramHasher:
    def __init__(
        self,
        buckets: int = 50_000,
        sizes: Sequence[int] = (3, 4),
        k: int = 14,
    ) -> None:
        self.buckets = buckets
        self.sizes = tuple(sizes)
        self.k = k
        self.cache: dict[str, np.ndarray] = {}

    def __call__(self, word: str) -> np.ndarray:
        cached = self.cache.get(word)
        if cached is not None:
            return cached

        wrapped = f"<{word}>"
        grams = [
            wrapped[i : i + n]
            for n in self.sizes
            for i in range(len(wrapped) - n + 1)
        ]
        if not grams:
            grams = [wrapped]
        if len(grams) > self.k:
            indices = np.linspace(0, len(grams) - 1, self.k).round().astype(int)
            grams = [grams[int(idx)] for idx in indices]

        hashed = np.zeros(self.k, dtype=np.int32)
        for j, gram in enumerate(grams):
            hashed[j] = 1 + zlib.crc32(gram.encode("utf-8")) % (self.buckets - 1)
        self.cache[word] = hashed
        return hashed


def _encode_tokens(
    tokens: Sequence[str],
    vocab: Vocab,
    hasher: NgramHasher,
    max_len: int,
) -> tuple[np.ndarray, np.ndarray]:
    trimmed = tokens[:max_len]
    if not trimmed:
        return (
            np.array([UNK_ID], dtype=np.int32),
            np.zeros((1, hasher.k), dtype=np.int32),
        )
    ids = np.array(vocab.encode(trimmed), dtype=np.int32)
    ngrams = np.stack([hasher(token) for token in trimmed]).astype(np.int32)
    return ids, ngrams


def _pad_batch(
    samples: Sequence[tuple[np.ndarray, np.ndarray]],
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    batch_size = len(samples)
    max_seq_len = max(len(item[0]) for item in samples)
    ngram_k = samples[0][1].shape[1]

    ids = np.zeros((batch_size, max_seq_len), dtype=np.int64)
    ngrams = np.zeros((batch_size, max_seq_len, ngram_k), dtype=np.int64)
    mask = np.zeros((batch_size, max_seq_len), dtype=bool)
    for idx, (sample_ids, sample_ngrams) in enumerate(samples):
        length = len(sample_ids)
        ids[idx, :length] = sample_ids
        ngrams[idx, :length] = sample_ngrams
        mask[idx, :length] = True

    return (
        torch.from_numpy(ids),
        torch.from_numpy(ngrams),
        torch.from_numpy(mask),
    )


class NgramEmbed(nn.Module):
    def __init__(self, buckets: int, dim: int) -> None:
        super().__init__()
        self.emb = nn.Embedding(buckets, dim, padding_idx=PAD_ID)

    def forward(self, ngrams: torch.Tensor) -> torch.Tensor:
        embedded = self.emb(ngrams)
        mask = (ngrams > 0).unsqueeze(-1).to(embedded.dtype)
        return (embedded * mask).sum(dim=2) / mask.sum(dim=2).clamp(min=1.0)


class BiGRUClassifier(nn.Module):
    def __init__(
        self,
        vocab_size: int,
        cfg: Mapping[str, Any],
        tok: Mapping[str, Any],
    ) -> None:
        super().__init__()
        emb_dim = int(cfg["emb_dim"])
        hidden = int(cfg["hidden"])
        layers = int(cfg["layers"])
        dropout = float(cfg["dropout"])

        self.emb = nn.Embedding(vocab_size, emb_dim, padding_idx=PAD_ID)
        self.ngram = (
            NgramEmbed(int(tok["ngram_buckets"]), emb_dim)
            if bool(cfg["use_ngram"])
            else None
        )
        self.drop = nn.Dropout(dropout)
        self.rnn = nn.GRU(
            emb_dim,
            hidden,
            num_layers=layers,
            batch_first=True,
            bidirectional=True,
            dropout=dropout if layers > 1 else 0.0,
        )
        self.head = nn.Sequential(
            nn.Linear(4 * hidden, hidden),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden, 2),
        )

    def forward(
        self,
        ids: torch.Tensor,
        ngrams: torch.Tensor,
        mask: torch.Tensor,
    ) -> torch.Tensor:
        x = self.emb(ids)
        if self.ngram is not None:
            x = x + self.ngram(ngrams)
        x = self.drop(x)
        lengths = mask.sum(dim=1).cpu()
        packed = nn.utils.rnn.pack_padded_sequence(
            x,
            lengths,
            batch_first=True,
            enforce_sorted=False,
        )
        out, _ = self.rnn(packed)
        out, _ = nn.utils.rnn.pad_packed_sequence(
            out,
            batch_first=True,
            total_length=ids.size(1),
        )
        mask_expanded = mask.unsqueeze(-1)
        max_pool = out.masked_fill(~mask_expanded, -1e4).max(dim=1).values
        mean_pool = (out * mask_expanded).sum(dim=1) / mask_expanded.sum(
            dim=1
        ).clamp(min=1)
        return self.head(self.drop(torch.cat([max_pool, mean_pool], dim=-1)))


class TransformerClassifier(nn.Module):
    def __init__(
        self,
        vocab_size: int,
        cfg: Mapping[str, Any],
        tok: Mapping[str, Any],
    ) -> None:
        super().__init__()
        d_model = int(cfg["d_model"])
        dropout = float(cfg["dropout"])

        self.emb = nn.Embedding(vocab_size, d_model, padding_idx=PAD_ID)
        self.ngram = (
            NgramEmbed(int(tok["ngram_buckets"]), d_model)
            if bool(cfg["use_ngram"])
            else None
        )
        self.pos = nn.Embedding(int(tok["max_len"]), d_model)
        self.drop = nn.Dropout(dropout)
        layer = nn.TransformerEncoderLayer(
            d_model,
            int(cfg["heads"]),
            int(cfg["ff"]),
            dropout,
            activation="gelu",
            batch_first=True,
            norm_first=True,
        )
        self.enc = nn.TransformerEncoder(
            layer,
            int(cfg["layers"]),
            norm=nn.LayerNorm(d_model),
            enable_nested_tensor=False,
        )
        self.att = nn.Linear(d_model, 1)
        self.head = nn.Sequential(
            nn.Linear(2 * d_model, d_model),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(d_model, 2),
        )

    def forward(
        self,
        ids: torch.Tensor,
        ngrams: torch.Tensor,
        mask: torch.Tensor,
    ) -> torch.Tensor:
        _, seq_len = ids.shape
        x = self.emb(ids)
        if self.ngram is not None:
            x = x + self.ngram(ngrams)
        x = x + self.pos(torch.arange(seq_len, device=ids.device)).unsqueeze(0)
        x = self.drop(x)
        hidden = self.enc(x, src_key_padding_mask=~mask)
        weights = self.att(hidden).squeeze(-1).masked_fill(~mask, -1e4).softmax(dim=1)
        att_pool = (hidden * weights.unsqueeze(-1)).sum(dim=1)
        mask_expanded = mask.unsqueeze(-1)
        mean_pool = (hidden * mask_expanded).sum(dim=1) / mask_expanded.sum(
            dim=1
        ).clamp(min=1)
        return self.head(torch.cat([att_pool, mean_pool], dim=-1))


def build_audio_text_model(
    cfg: Mapping[str, Any],
    vocab_size: int,
    tok: Mapping[str, Any],
) -> nn.Module:
    arch = cfg.get("arch")
    if arch == "bigru":
        return BiGRUClassifier(vocab_size, cfg, tok)
    if arch == "transformer":
        return TransformerClassifier(vocab_size, cfg, tok)
    raise VideoProcessingError(AIModerationMessage.INVALID_AUDIO_CHECKPOINT.value)


class AudioTextPredictor:
    def __init__(
        self,
        model: nn.Module,
        vocab: Vocab,
        tok: Mapping[str, Any],
        device: torch.device,
    ) -> None:
        self.device = device
        self.model = model.to(device).eval()
        self.vocab = vocab
        self.tok = dict(tok)
        self.max_len = int(tok["max_len"])
        self.hasher = NgramHasher(
            buckets=int(tok["ngram_buckets"]),
            sizes=[int(size) for size in tok["ngram_sizes"]],
            k=int(tok["ngram_k"]),
        )

    def predict_proba(
        self,
        texts: Sequence[str],
        batch_size: int = 64,
    ) -> np.ndarray:
        if not texts:
            return np.zeros((0, 2), dtype=np.float32)

        encoded = [
            _encode_tokens(tokenize_text(text), self.vocab, self.hasher, self.max_len)
            for text in texts
        ]
        outputs: list[np.ndarray] = []
        with torch.inference_mode():
            for start in range(0, len(encoded), batch_size):
                ids, ngrams, mask = _pad_batch(encoded[start : start + batch_size])
                logits = self.model(
                    ids.to(self.device),
                    ngrams.to(self.device),
                    mask.to(self.device),
                )
                outputs.append(torch.softmax(logits, dim=-1).cpu().numpy())

        return np.concatenate(outputs, axis=0)


def _load_from_directory(
    folder: Path,
    device: torch.device,
) -> AudioTextPredictor:
    config_path = folder / "config.json"
    vocab_path = folder / "vocab.json"
    weights_path = folder / "model.pt"
    if not (config_path.is_file() and vocab_path.is_file() and weights_path.is_file()):
        raise VideoProcessingError(
            AIModerationMessage.AUDIO_CHECKPOINT_NOT_FOUND.value.format(path=folder)
        )

    try:
        meta = json.loads(config_path.read_text(encoding="utf-8"))
        vocab_list = json.loads(vocab_path.read_text(encoding="utf-8"))
        state_dict = torch.load(weights_path, map_location="cpu", weights_only=True)
    except Exception as exc:
        raise VideoProcessingError(
            AIModerationMessage.AUDIO_CHECKPOINT_LOAD_FAILED.value
        ) from exc

    return _build_predictor_from_parts(meta, vocab_list, state_dict, device)


def _build_predictor_from_parts(
    meta: object,
    vocab_list: object,
    state_dict: object,
    device: torch.device,
) -> AudioTextPredictor:
    if (
        not isinstance(meta, Mapping)
        or "cfg" not in meta
        or "tok" not in meta
        or not isinstance(meta["cfg"], Mapping)
        or not isinstance(meta["tok"], Mapping)
        or not isinstance(vocab_list, list)
        or not vocab_list
        or not all(isinstance(token, str) for token in vocab_list)
        or not isinstance(state_dict, Mapping)
    ):
        raise VideoProcessingError(AIModerationMessage.INVALID_AUDIO_CHECKPOINT.value)

    vocab = Vocab(vocab_list)
    model = build_audio_text_model(meta["cfg"], len(vocab), meta["tok"])
    try:
        model.load_state_dict(state_dict)
    except (RuntimeError, TypeError) as exc:
        raise VideoProcessingError(
            AIModerationMessage.AUDIO_CHECKPOINT_MODEL_MISMATCH.value
        ) from exc

    return AudioTextPredictor(
        model=model,
        vocab=vocab,
        tok=meta["tok"],
        device=device,
    )


def load_audio_text_predictor(
    checkpoint_path: str | Path,
    device: torch.device,
) -> AudioTextPredictor:
    path = Path(checkpoint_path)
    if path.is_dir():
        return _load_from_directory(path, device)
    if not path.is_file():
        raise VideoProcessingError(
            AIModerationMessage.AUDIO_CHECKPOINT_NOT_FOUND.value.format(path=path)
        )

    try:
        checkpoint = torch.load(path, map_location="cpu", weights_only=False)
    except Exception as exc:
        raise VideoProcessingError(
            AIModerationMessage.AUDIO_CHECKPOINT_LOAD_FAILED.value
        ) from exc

    if not isinstance(checkpoint, Mapping):
        raise VideoProcessingError(AIModerationMessage.INVALID_AUDIO_CHECKPOINT.value)

    required_keys = {"model_state_dict", "cfg", "tok", "vocab"}
    if not required_keys.issubset(checkpoint):
        raise VideoProcessingError(AIModerationMessage.INVALID_AUDIO_CHECKPOINT.value)

    return _build_predictor_from_parts(
        meta={"cfg": checkpoint["cfg"], "tok": checkpoint["tok"]},
        vocab_list=checkpoint["vocab"],
        state_dict=checkpoint["model_state_dict"],
        device=device,
    )
