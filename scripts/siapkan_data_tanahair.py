"""Siapkan data resmi Ina-Geoportal (tanahair.indonesia.go.id) untuk pipeline.

Yang dilakukan:
1. Membaca batas wilayah dari File Geodatabase BATASWILAYAH_* (kabkota/kecamatan/desa).
2. Menulis AOI GeoJSON dengan kolom wajib ``region_name`` & ``zone_type``.
3. Menggabungkan tile DEMNAS (CRS-nya tidak tersimpan di file -> dianggap EPSG:4326),
   memotongnya ke sekitar AOI, dan menambal area di luar cakupan tile dengan DEM
   cadangan (default: Copernicus GLO-30, datum vertikal sama EGM2008) bila ada.
"""
from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

import geopandas as gpd
import numpy as np
import pyogrio
import rasterio
from rasterio.io import MemoryFile
from rasterio.merge import merge
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject
from scipy import ndimage
from shapely import force_2d

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

warnings.filterwarnings("ignore", message="organizePolygons.*")

from src.data_pipeline.schema import validate_layer  # noqa: E402

DEFAULT_BASE = PROJECT_ROOT / "data" / "data download"
DEFAULT_DEM_OUT = PROJECT_ROOT / "data" / "raw" / "demnas_bandar_lampung.tif"
DEFAULT_FALLBACK_DEM = PROJECT_ROOT / "data" / "raw" / "dem_bandar_lampung.tif"

LAYERS = {
    "kabkota": ("KABKOTA", "BATAS_KABKOTA_AR"),
    "kecamatan": ("KECAMATAN", "BATAS_KECAMATAN_AR"),
    "desa": ("DESA", "BATAS_DESAKEL_AR"),
}


def resolve_gdb(base_dir: Path, kind: str) -> Path:
    """Cari folder FileGDB asli (kadang terekstrak bertingkat di dalam folder .gdb)."""
    prefix = f"BATASWILAYAH_{kind}"
    candidates = [
        p for p in base_dir.rglob("*.gdb")
        if p.is_dir() and (p / "gdb").exists() and p.name.upper().startswith(prefix)
    ]
    if not candidates:
        raise FileNotFoundError(
            f"FileGDB {prefix}* tidak ditemukan di {base_dir}. "
            "Ekstrak zip BATASWILAYAH terlebih dahulu."
        )
    return sorted(candidates, key=lambda p: len(str(p)))[0]


def select_aoi(base_dir: Path, level: str, name: str, kecamatan: str | None, kota: str) -> gpd.GeoDataFrame:
    kind, layer = LAYERS[level]
    gdb = resolve_gdb(base_dir, kind)
    safe_name = name.replace("'", "''")
    safe_kota = kota.replace("'", "''")
    if level == "kabkota":
        where = f"WADMKK = '{safe_name}'"
    elif level == "kecamatan":
        where = f"WADMKC = '{safe_name}' AND WADMKK = '{safe_kota}'"
    else:
        where = f"NAMOBJ = '{safe_name}' AND WADMKK = '{safe_kota}'"
        if kecamatan:
            where += f" AND WADMKC = '{kecamatan.replace(chr(39), chr(39) * 2)}'"

    g = pyogrio.read_dataframe(gdb, layer=layer, where=where)
    if g.empty:
        import difflib

        key = {"kabkota": "WADMKK", "kecamatan": "WADMKC", "desa": "NAMOBJ"}[level]
        hint = f"Tidak ada fitur cocok: {where} di {gdb.name}"
        try:
            if level == "kabkota":
                ref = pyogrio.read_dataframe(
                    gdb, layer=layer, columns=["WADMKK"], read_geometry=False
                )
                names = sorted(ref["WADMKK"].dropna().unique())
            else:
                ref = pyogrio.read_dataframe(
                    gdb, layer=layer, where=f"WADMKK = '{safe_kota}'",
                    columns=["NAMOBJ", "WADMKC", "WADMKK"], read_geometry=False,
                )
                if kecamatan and not ref.empty:
                    sub = ref[ref["WADMKC"].str.casefold() == kecamatan.casefold()]
                    if not sub.empty:
                        ref = sub
                names = sorted(ref[key].dropna().unique()) if not ref.empty else []
            close = difflib.get_close_matches(name, names, n=8, cutoff=0.35)
            contains = [n for n in names if name.casefold() in n.casefold()][:10]
            sug = list(dict.fromkeys(contains + close))
            if sug:
                hint += "\nMungkin maksud Anda: " + ", ".join(sug)
            if names:
                hint += (
                    f"\nTersedia {len(names)} nama pada level {level} untuk wilayah ini."
                    " Jalankan dengan --list untuk melihat daftar lengkap."
                )
        except Exception:
            pass
        raise ValueError(hint)
    if len(g) > 1:
        cols = [c for c in ("NAMOBJ", "WADMKC", "WADMKK", "WADMPR") if c in g.columns]
        raise ValueError(
            f"Ditemukan {len(g)} fitur untuk {where}; perjelas nama/kecamatan:\n"
            + g[cols].to_string(index=False)
        )
    return g.to_crs(4326)


def write_aoi(g: gpd.GeoDataFrame, out_path: Path, region_name: str, zone_type: str) -> gpd.GeoDataFrame:
    geom = force_2d(g.geometry.union_all())
    if geom.geom_type not in ("Polygon", "MultiPolygon"):
        raise ValueError(f"Geometri AOI bukan Polygon/MultiPolygon: {geom.geom_type}")
    aoi = gpd.GeoDataFrame(
        {"region_name": [region_name], "zone_type": [zone_type]},
        geometry=[geom],
        crs=4326,
    )
    validate_layer(aoi, "aoi")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    aoi.to_file(out_path, driver="GeoJSON")
    return aoi


def _fill_nearest(arr: np.ndarray, valid: np.ndarray) -> np.ndarray:
    if valid.all():
        return arr
    _, idx = ndimage.distance_transform_edt(~valid, return_indices=True)
    return arr[tuple(idx)]


def _open_with_crs(path: Path, memfiles: list):
    """Buka raster; bila CRS kosong, bungkus salinan di memori dengan CRS EPSG:4326."""
    src = rasterio.open(path)
    if src.crs is not None:
        return src
    with rasterio.open(path) as s:
        profile = s.profile.copy()
        profile.update(crs="EPSG:4326", count=1)
        data = s.read(1)
    mem = MemoryFile()
    dst = mem.open(**profile)
    dst.write(data, 1)
    memfiles.append(mem)
    src.close()
    return dst


def build_dem(
    base_dir: Path,
    aoi: gpd.GeoDataFrame,
    out_path: Path,
    fallback_dem: Path | None,
    buffer_deg: float = 0.01,
) -> dict:
    tiles = sorted(base_dir.glob("DEMNAS_*.tif"))
    if not tiles:
        raise FileNotFoundError(f"Tidak ada DEMNAS_*.tif di {base_dir}")

    memfiles: list[MemoryFile] = []
    srcs = []
    try:
        for t in tiles:
            srcs.append(_open_with_crs(t, memfiles))
        mosaic, mosaic_transform = merge(srcs, nodata=np.nan, dtype="float32", resampling=Resampling.nearest)
    finally:
        for s in srcs:
            s.close()

    band = mosaic[0]
    res_x, res_y = mosaic_transform.a, -mosaic_transform.e
    x0, y_top = mosaic_transform.c, mosaic_transform.f

    west, south, east, north = aoi.total_bounds
    b_west, b_south, b_east, b_north = west - buffer_deg, south - buffer_deg, east + buffer_deg, north + buffer_deg

    # grid output mengikuti bbox AOI+Buffer; bagian di luar cakupan tile dibiarkan NaN dulu
    col0 = int(np.floor((b_west - x0) / res_x))
    col1 = int(np.ceil((b_east - x0) / res_x))
    row0 = int(np.floor((y_top - b_north) / res_y))
    row1 = int(np.ceil((y_top - b_south) / res_y))
    crop_h, crop_w = row1 - row0, col1 - col0
    crop = np.full((crop_h, crop_w), np.nan, dtype="float32")
    crop_transform = Affine(res_x, 0.0, x0 + col0 * res_x, 0.0, -res_y, y_top - row0 * res_y)

    # tempel bagian tile yang beririsan dengan grid output
    src_r0, src_r1 = max(0, row0), min(band.shape[0], row1)
    src_c0, src_c1 = max(0, col0), min(band.shape[1], col1)
    if src_r1 > src_r0 and src_c1 > src_c0:
        crop[src_r0 - row0:src_r1 - row0, src_c0 - col0:src_c1 - col0] = \
            band[src_r0:src_r1, src_c0:src_c1].astype("float32")

    m_left = x0
    m_top = y_top
    m_right = x0 + band.shape[1] * res_x
    m_bottom = y_top - band.shape[0] * res_y

    gap_mask = ~np.isfinite(crop)
    gap_px = int(gap_mask.sum())
    missing_before_fill = gap_px

    # perkiraan porsi bbox AOI yang jatuh di luar cakupan tile DEMNAS
    aoi_gap_frac = 0.0
    if gap_px:
        from shapely.geometry import box

        aoi_box = box(west, south, east, north)
        covered = box(max(west, m_left), max(south, m_bottom), min(east, m_right), min(north, m_top))
        if covered.is_empty:
            aoi_gap_frac = 1.0
        else:
            aoi_gap_frac = 1.0 - (aoi_box.intersection(covered).area / aoi_box.area)

    fill_source = None
    filled_px = 0
    if gap_px and fallback_dem is not None and Path(fallback_dem).exists():
        with rasterio.open(fallback_dem) as fsrc:
            fb = np.full(crop.shape, np.nan, dtype="float32")
            reproject(
                source=rasterio.band(fsrc, 1),
                destination=fb,
                src_transform=fsrc.transform,
                src_crs=fsrc.crs,
                src_nodata=fsrc.nodata,
                dst_transform=crop_transform,
                dst_crs="EPSG:4326",
                dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )
        fill_mask = gap_mask & np.isfinite(fb)
        crop[fill_mask] = fb[fill_mask]
        filled_px = int(fill_mask.sum())
        fill_source = str(fallback_dem)
        gap_px_after = int((~np.isfinite(crop)).sum())
        if gap_px_after:
            print(f"  catatan: {gap_px_after} piksel tetap kosong setelah isi DEM cadangan")
    elif gap_px:
        print(f"  catatan: {gap_px} piksel di luar cakupan tile tidak bisa ditambal (DEM cadangan tidak ada)")

    if not np.isfinite(crop).all():
        crop = _fill_nearest(crop, np.isfinite(crop))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    profile = {
        "driver": "GTiff",
        "height": crop.shape[0],
        "width": crop.shape[1],
        "count": 1,
        "dtype": "float32",
        "crs": "EPSG:4326",
        "transform": crop_transform,
        "nodata": np.nan,
        "compress": "deflate",
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
    }
    with rasterio.open(out_path, "w", **profile) as dst:
        dst.write(crop, 1)

    stats = {
        "tiles": [t.name for t in tiles],
        "mosaic_bounds": [x0, y_top - band.shape[0] * res_y, x0 + band.shape[1] * res_x, y_top],
        "crop_shape": list(crop.shape),
        "gap_pixels_in_bbox": missing_before_fill,
        "gap_pixels_filled": filled_px,
        "gap_fraction_of_bbox": round(aoi_gap_frac, 4),
        "fallback_dem": fill_source,
        "elev_min": float(crop.min()),
        "elev_max": float(crop.max()),
    }
    return stats


def list_names(base_dir: Path, level: str, kecamatan: str | None, kota: str) -> None:
    """Cetak daftar nama wilayah resmi untuk level tertentu."""
    kind, layer = LAYERS[level]
    gdb = resolve_gdb(base_dir, kind)
    if level == "kabkota":
        ref = pyogrio.read_dataframe(gdb, layer=layer, columns=["WADMKK"], read_geometry=False)
        for nama in sorted(ref["WADMKK"].dropna().unique()):
            print(nama)
        return
    safe_kota = kota.replace("'", "''")
    ref = pyogrio.read_dataframe(
        gdb, layer=layer, where=f"WADMKK = '{safe_kota}'",
        columns=["NAMOBJ", "WADMKC", "WADMKK"], read_geometry=False,
    )
    if level == "kecamatan":
        for nama in sorted(ref["WADMKC"].dropna().unique()):
            print(nama)
        return
    if kecamatan:
        ref = ref[ref["WADMKC"].str.casefold() == kecamatan.casefold()]
        if ref.empty:
            print(f"(tidak ada data untuk kecamatan {kecamatan!r} di {kota!r})")
            return
    for kec, grp in ref.groupby("WADMKC"):
        print(f"\n[{kec}]")
        for nama in sorted(grp["NAMOBJ"].dropna().unique()):
            print(f"  {nama}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Siapkan AOI + DEM dari data unduhan Ina-Geoportal")
    ap.add_argument("--base-dir", default=str(DEFAULT_BASE), help="Folder hasil unduhan tanahair")
    ap.add_argument("--level", choices=list(LAYERS), default="kabkota")
    ap.add_argument("--name", default=None, help="Nama kabkota/kecamatan/desa (wajib kecuali --list)")
    ap.add_argument("--kecamatan", default=None, help="Filter kecamatan (opsional, untuk level desa)")
    ap.add_argument("--kota", default="Kota Bandar Lampung", help="Nama WADMKK untuk level kecamatan/desa")
    ap.add_argument("--region-name", default=None, help="Isi kolom region_name (default: --name lowercase slug)")
    ap.add_argument("--zone-type", choices=["dense", "residential"], default="dense")
    ap.add_argument("--out-aoi", default=None, help="Default: data/raw/aoi_<nama>.geojson")
    ap.add_argument("--dem-out", default=str(DEFAULT_DEM_OUT))
    ap.add_argument("--fallback-dem", default=str(DEFAULT_FALLBACK_DEM))
    ap.add_argument("--dem-buffer-deg", type=float, default=0.01)
    ap.add_argument("--skip-dem", action="store_true")
    ap.add_argument("--list", action="store_true", help="Tampilkan daftar nama wilayah yang tersedia lalu keluar")
    args = ap.parse_args()

    base_dir = Path(args.base_dir)
    if args.list:
        list_names(base_dir, args.level, args.kecamatan, args.kota)
        return
    if args.name is None:
        ap.error("--name wajib diisi (atau jalankan --list untuk melihat nama yang tersedia)")
    if args.level != "kabkota" and args.name == "Kota Bandar Lampung":
        ap.error("Untuk level kecamatan/desa, isi --name dengan nama wilayah (lihat --list)")
    g = select_aoi(base_dir, args.level, args.name, args.kecamatan, args.kota)
    region_name = args.region_name or args.name.strip().lower().replace(" ", "_")
    if args.out_aoi:
        out_aoi = Path(args.out_aoi)
    else:
        import re

        slug = re.sub(r"[^a-z0-9]+", "_", args.name.lower()).strip("_")
        out_aoi = PROJECT_ROOT / "data" / "raw" / f"aoi_{slug}.geojson"
    aoi = write_aoi(g, out_aoi, region_name, args.zone_type)
    print(f"AOI tersimpan: {out_aoi}")
    print(f"  region_name={region_name!r} | zone_type={args.zone_type!r} | CRS={aoi.crs}")
    print(f"  bounds: {[round(v, 4) for v in aoi.total_bounds]}")
    print(f"  luas: {aoi.to_crs(aoi.estimate_utm_crs()).area.sum() / 1e6:.2f} km2")
    print(f"  geometri: {aoi.geometry.iloc[0].geom_type} "
          f"({len(getattr(aoi.geometry.iloc[0], 'geoms', [aoi.geometry.iloc[0]]))} bagian)")

    if not args.skip_dem:
        fallback = Path(args.fallback_dem) if args.fallback_dem else None
        stats = build_dem(base_dir, aoi, Path(args.dem_out), fallback, args.dem_buffer_deg)
        print(f"DEM tersimpan: {args.dem_out}")
        for k, v in stats.items():
            print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
