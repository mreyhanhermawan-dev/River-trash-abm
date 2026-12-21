"""Konversi Profil_TPS_Bandar_Lampung.xlsx -> data/raw/tps_points.geojson."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import geopandas as gpd
import pandas as pd
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_XLSX = PROJECT_ROOT / "data" / "data download" / "Profil_TPS_Bandar_Lampung.xlsx"
DEFAULT_OUT = PROJECT_ROOT / "data" / "raw" / "tps_points.geojson"
PARAMS_PATH = PROJECT_ROOT / "config" / "default_params.yaml"


def parse_capacity_to_kg(text, default_kg: float) -> tuple[float, bool]:
    """'8 Ton' -> 8000; '2,5 Ton/hari' -> 2500; selain satuan ton -> default + flag False."""
    if pd.isna(text):
        return default_kg, False
    s = str(text).strip().lower().replace(",", ".")
    m = re.search(r"(\d+(?:\.\d+)?)\s*ton", s)
    if m:
        return float(m.group(1)) * 1000.0, True
    return default_kg, False


def main() -> None:
    ap = argparse.ArgumentParser(description="Import data TPS dari Excel ke GeoJSON")
    ap.add_argument("--xlsx", default=str(DEFAULT_XLSX))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()

    params = yaml.safe_load(PARAMS_PATH.read_text(encoding="utf-8"))
    default_cap = float(params["simulation"]["default_tps_capacity_kg"])
    default_interval = int(params["simulation"]["default_pickup_interval_days"])

    # header kolom asli ada di baris kedua sheet 'Data TPS'
    df = pd.read_excel(args.xlsx, sheet_name="Data TPS", header=1)
    df = df.dropna(subset=["Koordinat Lat", "Koordinat Long"]).copy()
    df["lat"] = pd.to_numeric(df["Koordinat Lat"], errors="raise")
    df["lon"] = pd.to_numeric(df["Koordinat Long"], errors="raise")

    # buang duplikat persis (nama + koordinat)
    before = len(df)
    df = df.drop_duplicates(subset=["Nama TPS", "lat", "lon"], keep="first").reset_index(drop=True)
    dropped = before - len(df)

    parsed = df["Kapasitas"].apply(lambda v: parse_capacity_to_kg(v, default_cap))
    df["capacity_kg"] = [p[0] for p in parsed]
    df["kapasitas_terbaca"] = [p[1] for p in parsed]
    df["pickup_interval"] = default_interval
    df["tps_id"] = df["No"].apply(lambda n: f"TPS-{int(n):02d}")

    out = gpd.GeoDataFrame(
        {
            "tps_id": df["tps_id"],
            "capacity_kg": df["capacity_kg"],
            "pickup_interval": df["pickup_interval"],
            "nama_tps": df["Nama TPS"],
            "jenis": df["Jenis"],
            "kecamatan": df["Kecamatan"],
            "alamat": df["Alamat"],
            "kapasitas_asli": df["Kapasitas"],
            "kapasitas_terbaca": df["kapasitas_terbaca"],
            "timbulan_asli": df["Timbulan"],
        },
        geometry=gpd.points_from_xy(df["lon"], df["lat"]),
        crs=4326,
    )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.to_file(out_path, driver="GeoJSON")

    print(f"TPS: {len(out)} titik (duplikat persis dibuang: {dropped})")
    print("Kapasitas non-ton memakai default %.0f kg: %d" % (default_cap, int((~out["kapasitas_terbaca"]).sum())))
    print(out.loc[~out["kapasitas_terbaca"], ["tps_id", "nama_tps", "kapasitas_asli"]].to_string(index=False))
    print("Tersimpan:", out_path)


if __name__ == "__main__":
    main()
