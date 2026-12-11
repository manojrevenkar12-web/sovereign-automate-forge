"""
Keyed randomness, vectorised: every draw is a pure function of named keys (seed, case, week, purpose), never of call
order. Every strategy meets the same tasks, the same injected documents and the same model slips; a comparison of
designs compares the designs, not the dice.
"""

from __future__ import annotations

import hashlib

import numpy as np

_M1, _M2, _G = np.uint64(0xBF58476D1CE4E5B9), np.uint64(0x94D049BB133111EB), np.uint64(0x9E3779B97F4A7C15)


def _mix(x: np.ndarray) -> np.ndarray:
    with np.errstate(over="ignore"):
        x = (x + _G).astype(np.uint64)
        x = (x ^ (x >> np.uint64(30))) * _M1
        x = (x ^ (x >> np.uint64(27))) * _M2
        return x ^ (x >> np.uint64(31))


def tag(*parts: object) -> int:
    """A 64-bit constant for a purpose string and fixed keys."""
    return int.from_bytes(hashlib.blake2b(repr(parts).encode(), digest_size=8).digest(), "big")


def uniform(key: int, *arrays: np.ndarray) -> np.ndarray:
    """Uniform [0, 1) for each element of the broadcast arrays, fixed by `key` and the array values."""
    with np.errstate(over="ignore"):
        x = np.full(np.broadcast(*arrays).shape if arrays else (), np.uint64(key % 2**64), dtype=np.uint64)
        for a in arrays:
            x = _mix(x ^ (np.asarray(a).astype(np.uint64) * _G))
        x = _mix(x)
    return (x >> np.uint64(11)).astype(np.float64) / float(2**53)


def normal(key: int, *arrays: np.ndarray) -> np.ndarray:
    u1 = np.clip(uniform(key, *arrays), 1e-12, 1.0)
    u2 = uniform(key ^ 0x5DEECE66D, *arrays)
    return np.sqrt(-2 * np.log(u1)) * np.cos(2 * np.pi * u2)


def rng(*parts: object) -> np.random.Generator:
    """A generator for structural generation (tenants, tasks), seeded by named parts."""
    return np.random.default_rng(tag(*parts))
