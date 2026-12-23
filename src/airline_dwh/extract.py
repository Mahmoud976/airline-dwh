"""Extract: one month of BTS On-Time Performance data.

Source: US Bureau of Transportation Statistics, TranStats. Public, free, no
account. One zip per month holding a single 110-column CSV of every domestic
flight operated by a reporting carrier.
"""
from __future__ import annotations

import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

from . import config
from .logging_utils import get_logger

log = get_logger("airline_dwh.extract")


def month_zip(year: int, month: int, force: bool = False) -> Path:
    config.ensure_dirs()
    target = config.RAW_DIR / f"bts_{year}_{month:02d}.zip"
    if target.exists() and not force:
        log.info("raw month already present: %s", target.name)
        return target
    url = config.BTS_URL.format(year=year, month=month)
    log.info("downloading %s", url)
    urllib.request.urlretrieve(url, target)
    log.info("downloaded %.1f MB", target.stat().st_size / 1e6)
    return target


def _read_month_csv(zip_path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(zip_path) as zf:
        csv_name = next(n for n in zf.namelist() if n.endswith(".csv"))
        with zf.open(csv_name) as handle:
            frame = pd.read_csv(handle, usecols=config.USECOLS, dtype=str, low_memory=False)
    log.info("read %s rows from %s", f"{len(frame):,}", csv_name)
    return frame


def extract(year: int = config.DEFAULT_YEAR, month: int = config.DEFAULT_MONTH, source: str = "bts", force: bool = False) -> pd.DataFrame:
    """Return the raw month, or the committed sample when source="sample"."""
    if source == "sample":
        if not config.SAMPLE_CSV.exists():
            raise FileNotFoundError(f"sample missing: {config.SAMPLE_CSV}")
        frame = pd.read_csv(config.SAMPLE_CSV, dtype=str)
        log.info("loaded sample: %s rows", f"{len(frame):,}")
        return frame
    if source != "bts":
        raise ValueError(f"unknown source: {source!r}")
    return _read_month_csv(month_zip(year, month, force=force))
