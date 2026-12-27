"""CLI Fase 5: ekspor 4 layer GIS (risk, TPS, bottleneck, isochrones)."""
from __future__ import annotations

import argparse
import logging
import math
from pathlib import Path

from .gis_exporter import VALID_SCENARIOS, export_all_gis

logger = logging.getLogger("export")


def parse_distances(value) -> list[float] | None:
    """Parse ``--distances-m`` (mis. ``50,100,200``) menjadi list float."""
    if value is None:
        return None
    if isinstance(value, str):
        parts = [part.strip() for part in value.split(",") if part.strip()]
    else:
        parts = list(value)
    distances: list[float] = []
    for part in parts:
        try:
            num = float(part)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"distances-m tidak valid: {part!r}; contoh format: 50,100,200"
            ) from exc
        if not math.isfinite(num) or num <= 0:
            raise ValueError(f"distances-m harus > 0 dan finite: {part!r}")
        distances.append(num)
    if not distances:
        raise ValueError("distances-m kosong; contoh format: 50,100,200")
    return distances


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fase 5: ekspor layer GIS (GeoJSON EPSG:4326) dari output pipeline"
    )
    parser.add_argument(
        "--in-dir",
        required=True,
        help="Folder output pipeline (mis. data/processed_pilot_dense)",
    )
    parser.add_argument(
        "--scenario",
        default="S0",
        choices=list(VALID_SCENARIOS),
        help="Skenario untuk bottleneck_map & isochrones (default S0)",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="Folder output GeoJSON (default: <in-dir>/exports)",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path config YAML (default: otomatis sesuai versi folder input)",
    )
    parser.add_argument(
        "--distances-m",
        default=None,
        help="Override jarak isochrone, mis. '50,100,200'",
    )
    parser.add_argument(
        "--beta",
        type=float,
        default=None,
        help="Override uphill_penalty_beta untuk isochrones",
    )
    return parser


def _parse_args(argv=None):
    return build_parser().parse_args(argv)


def main(argv=None):
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = _parse_args(argv)
    try:
        distances = parse_distances(args.distances_m)
        outputs = export_all_gis(
            in_dir=args.in_dir,
            out_dir=args.out_dir,
            scenario=args.scenario,
            config_path=args.config,
            distances_m=distances,
            beta=args.beta,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        logger.error("Ekspor GIS gagal: %s", exc)
        raise SystemExit(1) from exc

    logger.info("Ekspor GIS selesai (scenario=%s):", args.scenario)
    for layer, path in outputs.items():
        logger.info("  %-16s -> %s", layer, Path(path))
    return outputs


if __name__ == "__main__":
    main()
