"""Optional, model-independent PyTorch probes. Importing this module requires no torch.

Use an eval-mode model and freeze the target, readout and validation split first.
For independent samples with scores [B] computed from features [B,N,C], use
g = torch.autograd.grad(scores.sum(), features)[0]. Models coupling samples need
the per-sample diagonal Jacobian instead. Save detached outputs near the data.
Keep signs and raw scales for statistics, rescaling only for display.
"""
import hashlib
import math
from contextlib import nullcontext


def _tensor(value, name, ranks):
    import torch
    if not isinstance(value, torch.Tensor) or not value.is_floating_point():
        raise TypeError(f"{name} must be a floating tensor")
    if (ranks is not None and value.ndim not in ranks) or not value.numel():
        raise ValueError(f"{name} must be nonempty with a compatible tensor rank")
    value = value.detach()
    if not torch.isfinite(value).all():
        raise ValueError(f"{name} contains NaN or infinity")
    return value


def _work_dtype(*values):
    import torch
    if len({v.device for v in values}) != 1:
        raise ValueError("Tensors must be on the same device")
    return torch.float64 if any(v.dtype == torch.float64 for v in values) else torch.float32


def _probe_precision(x):
    """Do not let an outer autocast round the matrix products back to low precision."""
    import torch
    device = x.device.type
    if device in ("cpu", "cuda") or (hasattr(torch, "amp") and
            getattr(torch.amp.autocast_mode, "is_autocast_available", lambda _: False)(device)):
        return torch.autocast(device_type=device, enabled=False)
    return nullcontext()


def cam_maps(features, gradients, *, relu=True):
    """Projected token Grad-CAM and HiResCAM-style maps, each [B,N].

    Supply matching [B,N,C] activations and gradients without special tokens.
    Grad-CAM averages gradients over N before the weighted channel sum.
    HiResCAM uses each token's own gradient. Set relu=False for signed evidence.
    These are layer-local sensitivities. Nonlinear downstream modules can break
    equivalence between map intensity and the effect of removing a token.
    """
    x = _tensor(features, "features", (3,))
    g = _tensor(gradients, "gradients", (3,))
    if x.shape != g.shape or type(relu) is not bool:
        raise ValueError("Require matching [B,N,C] inputs and a boolean relu")
    dtype = _work_dtype(x, g)
    x, g = x.to(dtype), g.to(dtype)
    maps = {"gradcam": (x * g.mean(1, keepdim=True)).sum(-1),
            "hirescam": (x * g).sum(-1)}
    for key, value in maps.items():
        _tensor(value, key, (2,))
    return {k: v.relu() if relu else v for k, v in maps.items()}


def attention_rollout(attentions, *, readout="cls", cls_index=0, residual=0.5):
    """Return [B,N] patch flow for layers in input-to-output order.

    Pass a sequence of post-softmax [B,H,T,T] or head-averaged [B,T,T]
    tensors, query rows and key columns. A stacked tensor needs a leading layer
    axis. Mixing is residual * I + (1 - residual) * mean_attention.
    readout='patch' averages output patch rows. Use cls_index=None when all
    tokens are patches. readout='cls' starts from the class token. Any mass
    reaching an input CLS is dropped without renormalization. Supply unpadded
    sequences. This measures routing, independent of value signs or class logits.
    """
    import torch
    if readout not in ("cls", "patch") or (cls_index is None and readout == "cls"):
        raise ValueError("Choose 'patch' or 'cls' with a valid class token")
    if type(residual) not in (int, float) or not 0 <= residual <= 1:
        raise ValueError("residual must be a number between zero and one")
    layers = list(attentions)
    if not layers:
        raise ValueError("At least one layer is required")
    row = None
    for layer in reversed(layers):
        a = _tensor(layer, "attention", (3, 4))
        tol = 0.005 if a.dtype in (torch.float16, torch.bfloat16) else 1e-5
        if a.size(-1) != a.size(-2) or (a < 0).any():
            raise ValueError("Require nonnegative square attention matrices")
        dtype = _work_dtype(a) if row is None else _work_dtype(a, row)
        mass = a.sum(-1, dtype=dtype)
        if (mass - 1).abs().max() > tol:
            raise ValueError("Rows must sum to one. Check softmax, masks and dropout.")
        a = a.mean(1, dtype=dtype) if a.ndim == 4 else a.to(dtype)
        b, n, _ = a.shape
        if row is None:
            patch = torch.ones(n, device=a.device, dtype=torch.bool)
            if cls_index is not None:
                if type(cls_index) is not int or not 0 <= cls_index < n or n < 2:
                    raise ValueError("Require one valid CLS token and at least one patch")
                patch[cls_index] = False
            start = patch if readout == "patch" else ~patch
            row = (start.to(dtype) / start.sum()).expand(b, 1, n)
        elif row.shape != (b, 1, n):
            raise ValueError("Batch and token count must match across layers")
        row = row.to(dtype)
        with _probe_precision(row):
            row = residual * row + (1 - residual) * torch.bmm(row, a / a.sum(-1, keepdim=True))
    return _tensor(row[:, 0, patch], "rollout", (2,))


def tcav_derivatives(gradients, cavs, *, pooling="sum"):
    """Signed TCAV directional derivatives [B,K] for K pre-fitted CAVs.

    Supply [B,C] or [B,N,C] gradients and oriented [K,C] or [C] directions
    in exactly the same feature coordinates. Convert standardized probe weights
    to input coordinates first. Each direction is L2-normalized. Pooling 'sum'
    applies one unit shift per token, 'mean' averages token sensitivities.
    (d > 0).float().mean(0) estimates the sample fraction with positive response.
    Report ties, repeated probe fits and control directions separately. Positive
    derivatives alone cannot validate a concept name or establish causal impact.
    """
    import torch
    g = _tensor(gradients, "gradients", (2, 3))
    c = _tensor(cavs, "cavs", (1, 2))
    if c.size(-1) != g.size(-1) or pooling not in ("sum", "mean"):
        raise ValueError("Match feature dimensions and choose sum or mean pooling")
    dtype = _work_dtype(g, c)
    g = g.to(dtype)
    c = c.reshape(-1, c.size(-1)).to(dtype)
    # Scaling before the norm keeps tiny or large finite directions usable.
    scale = c.abs().amax(1, keepdim=True)
    if (scale == 0).any():
        raise ValueError("Each CAV must be nonzero")
    c = c / scale
    norm = torch.linalg.vector_norm(c, dim=1, keepdim=True)
    if g.ndim == 3:
        g = g.sum(1) if pooling == "sum" else g.mean(1)
    with _probe_precision(g):
        return _tensor(g @ (c / norm).T, "TCAV derivative", (2,))


def region_deletion(score_fn, features, importance, *, fraction=.05, draws=16,
                    seed=111, fill=0.0, sample_ids=None):
    """Paired deletion of high, low and random equal-count regions.

    features [B,N,...] contains N equal-area regions per sample. importance
    [B,N] orders them from high to low with randomly broken ties. Choose
    0 < fraction <= .5 so top and bottom do not overlap. The region count is
    rounded up, capped at floor(N/2), and returned as 'count'. Fill may be a
    scalar or a tensor broadcastable to features, e.g. a train-only mean.
    score_fn must be deterministic, return [B] and use the same frozen target
    and support on every call. The model is called draws+3 times under no_grad.
    Drops are original minus masked scores. random_drop is [B,draws], all other
    scores [B]. Compare signs before combining samples. This feature intervention
    may move inputs off distribution. Use the same seed across paired methods.
    Pass stable, unique strings in sample_ids to keep random regions and tie
    breaks aligned across reordered or split batches. Omitting sample_ids
    retains the original order-dependent stream. No IDs appear in the output.
    """
    import torch
    x = _tensor(features, "features", None)
    s = _tensor(importance, "importance", (2,))
    if x.shape[:2] != s.shape or x.device != s.device or s.size(1) < 2:
        raise ValueError("Require matching [B,N] locations and at least two regions")
    if type(fraction) not in (int, float) or not 0 < fraction <= .5:
        raise ValueError("fraction must be in (0, .5]")
    if type(draws) is not int or draws < 1 or type(seed) is not int or not callable(score_fn):
        raise ValueError("Require positive integer draws, integer seed and callable score_fn")
    b, n = s.shape
    k = min(math.ceil(fraction * n), n // 2)
    replacement = torch.as_tensor(fill, dtype=x.dtype, device=x.device).detach()
    if not torch.isfinite(replacement).all():
        raise ValueError("fill must be finite")
    try:
        replacement = torch.broadcast_to(replacement, x.shape)
    except RuntimeError as exc:
        raise ValueError("fill must broadcast to features") from exc
    if sample_ids is None:
        generators = [torch.Generator(device="cpu").manual_seed(seed)] * b
    else:
        if (not isinstance(sample_ids, (list, tuple)) or len(sample_ids) != b or
                any(not isinstance(v, str) or not v or v.strip() != v for v in sample_ids)
                or len(set(sample_ids)) != b):
            raise ValueError("Use one unique nonempty string ID per sample")
        generators = []
        for key in sample_ids:
            token = hashlib.sha256(f"{seed}:{key}".encode("utf-8")).digest()[:8]
            generators.append(torch.Generator(device="cpu").manual_seed(int.from_bytes(token, "big")))

    def permutation():
        return torch.stack([torch.randperm(n, generator=gen, device="cpu")
                            for gen in generators]).to(x.device)

    @torch.no_grad()
    def score(indices=None):
        if indices is None:
            masked = x.clone()
        else:
            mask = torch.zeros_like(s, dtype=torch.bool).scatter_(1, indices, True)
            masked = torch.where(mask.reshape(b, n, *([1]*(x.ndim-2))), replacement, x)
        result = _tensor(score_fn(masked), "score_fn output", (1,))
        if result.shape != (b,) or result.device != x.device:
            raise ValueError("score_fn must return one score per sample on the input device")
        return result.to(_work_dtype(result)).clone()

    perm = permutation()
    order = perm.gather(1, s.gather(1, perm).argsort(descending=True, stable=True))
    original = score()
    high = original - score(order[:, :k])
    low = original - score(order[:, -k:])
    random = torch.stack([original - score(permutation()[:, :k]) for _ in range(draws)], 1)
    effects = dict(high_drop=high, low_drop=low, random_drop=random,
                   high_minus_random=high-random.mean(1), high_minus_low=high-low)
    for key, effect in effects.items():
        _tensor(effect, key, (1, 2))
    return dict(count=k, original=original, **effects)
