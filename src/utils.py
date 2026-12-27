"""Helper primitif bersama untuk modul ``src`` (parsing, JSON, statistik aman)."""
from __future__ import annotations

import math
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd


def as_float(value, default: float = 0.0) -> float:
    """Konversi nilai ke float finite; nilai gagal/non-finite -> ``default``."""
    try:
        val = float(value)
    except (TypeError, ValueError):
        return float(default)
    return val if np.isfinite(val) else float(default)


def as_bool(value, default: bool = False) -> bool:
    """Konversi nilai bool/teks/NaN ke bool dengan fallback ``default``."""
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if value is None:
        return bool(default)
    try:
        if pd.isna(value):
            return bool(default)
    except (TypeError, ValueError):
        pass
    return str(value).strip().lower() in {"true", "1", "yes", "y"}


def json_default(value):
    """Serializer fallback untuk ``json.dumps`` (numpy, tanggal, Path, set/tuple)."""
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (set, tuple)):
        return list(value)
    return str(value)


def safe_stats(values) -> tuple[float, float, float, float]:
    """Return (mean, std, median, ci95) atas nilai finite; NaN bila kosong."""
    arr = pd.to_numeric(pd.Series(values), errors="coerce").to_numpy(dtype=float)
    finite = arr[np.isfinite(arr)]
    n = len(finite)
    if n == 0:
        nan = float("nan")
        return nan, nan, nan, nan
    mean = float(np.mean(finite))
    std = float(np.std(finite, ddof=1)) if n > 1 else 0.0
    median = float(np.median(finite))
    ci95 = float(1.96 * std / math.sqrt(n))
    return mean, std, median, ci95


def safe_mean_std(values) -> tuple[float, float]:
    """Return (mean, std) finite; (0.0, 0.0) bila tidak ada nilai valid."""
    mean, std, _, _ = safe_stats(values)
    if not np.isfinite(mean):
        return 0.0, 0.0
    return mean, std
