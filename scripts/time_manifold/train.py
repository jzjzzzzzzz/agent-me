"""Train two small regularized maps onto an operation sphere and a signed stride circle.

Optional, offline NumPy fit. No dependence on the held-out speakers, test sets or prior labels.
"""

import json
import sys
from base64 import b64encode
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))
from app.temporal_metric import OPS, PHASE, UNITS, WEIGHTS, features, operands


def pairs(path):
    for line in (HERE / path).read_text("utf-8").splitlines():
        if line and not line.startswith("#"):
            yield line.split("\t")


def episode_data():
    for group, (op, d, zh, en) in enumerate(pairs("teach.tsv")):
        for text in (zh, en):
            assert op != "weekday" or int(d) == 0
            yield group, text, (op, int(d))


def calendar_data():
    for group, (d, zh, en) in enumerate(pairs("calendar.tsv")):
        for unit, z, e in (
            ("d", "天", "days"),
            ("w", "周", "weeks"),
            ("m", "月", "months"),
            ("y", "年", "years"),
        ):
            for frame in (zh.replace("U", z), en.replace("U", e)):
                frame = (
                    frame.replace("个天", "天")
                    .replace("个周", "周")
                    .replace("个年", "年")
                )
                # D and N are isolated placeholders; don't replace the initials of other words.
                import re

                frame = re.sub("(?<![a-zA-Z])D(?![a-zA-Z])", "2021-02-24", frame)
                frame = re.sub("(?<![a-zA-Z])N(?![a-zA-Z])", "7", frame)
                parsed = operands(frame)
                if not parsed:
                    raise ValueError(frame)
                yield group, parsed[2], (unit if int(d) else "reject", int(d))
            if not int(d):
                break


def fit(samples, ops):
    samples = list(samples)
    vocab = sorted(set().union(*(features(q) for _, q, _ in samples)))
    words = {t: i for i, t in enumerate(vocab)}
    joint = sorted({label for _, _, label in samples})
    n = len(samples)
    x = np.zeros((n, len(words)))
    y = np.zeros((n, len(ops) + 2 + len(joint)))
    for i, (_, text, (op, d)) in enumerate(samples):
        for k, v in features(text).items():
            x[i, words[k]] = v
        y[i, ops.index(op)] = 1
        y[i, len(ops) : len(ops) + 2] = PHASE.get(d, (0.0, 0.0))
        # Flat ablation has identical data, regularizer and features, but no product structure.
        y[i, len(ops) + 2 + joint.index((op, d))] = 1
    # Dual ridge solution. Each parallel pair has the same target; add a
    # graph penalty on language-flip differences as a separate invariance constraint.
    flips = x[0::2] - x[1::2]
    assert np.array_equal(y[0::2], y[1::2])
    x_aug = np.vstack([x, 0.55 * flips])
    y_aug = np.vstack([y, np.zeros((len(flips), y.shape[1]))])
    kernel = x_aug @ x_aug.T
    weights = x_aug.T @ np.linalg.solve(kernel + 0.30 * np.eye(len(kernel)), y_aug)
    scale = float(abs(weights).max()) / 127
    quantized = np.rint(weights / scale).astype(np.int8)
    print(
        "examples",
        n,
        "features",
        len(vocab),
        "coordinates",
        y.shape[1],
        "mean quantization error",
        round(float(np.mean(np.abs(x @ weights - x @ (quantized * scale)))), 6),
    )
    return {
        "joint": joint,
        "scale": round(scale, 10),
        "rows": {
            k: b64encode(row.tobytes()).decode()
            for k, row in zip(vocab, quantized, strict=True)
            if row.any()
        },
    }


def main():
    data = {
        "episodes": fit(episode_data(), OPS),
        "calendar": fit(calendar_data(), UNITS),
    }
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else WEIGHTS
    target.write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
