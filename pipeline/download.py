"""Download AEMO's public files, keep only our three batteries, delete the rest.

Three sources, all on https://nemweb.com.au and all free with no login:

  scada5   DISPATCH_UNIT_SCADA  measured MW at the start of every 5 minutes
  load5    DISPATCHLOAD         the 5-minute dispatch target and stored energy
  fast4    NEXT_DAY_FPPMW       measured and scheduled MW every 4 seconds

The 5-minute tables come as one file per month, because AEMO's daily copies
only go back a year. The 4-second files are taken one day at a time.
Each zip is read as a stream, filtered, then deleted straight away.

Usage:
    python -m pipeline.download history 2025-06 2026-11
    python -m pipeline.download fast 28
"""
import csv
import io
import re
import sys
import tempfile
import urllib.request
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import duckdb

BASE = "https://nemweb.com.au"
UNITS = ("MREHA1", "MREHA2", "MREHA3")
DB = Path(__file__).resolve().parent.parent / "data" / "blackbox.duckdb"

WORKERS = 6  # files handled at the same time

SCHEMA = """
CREATE TABLE IF NOT EXISTS scada5(t TIMESTAMP, unit VARCHAR, mw DOUBLE);
CREATE TABLE IF NOT EXISTS load5(t TIMESTAMP, unit VARCHAR, start_mw DOUBLE,
    target_mw DOUBLE, available_mw DOUBLE, stored_mwh DOUBLE);
CREATE TABLE IF NOT EXISTS fast4(t TIMESTAMP, interval_end TIMESTAMP, unit VARCHAR,
    mw DOUBLE, scheduled_mw DOUBLE, quality INTEGER);
CREATE TABLE IF NOT EXISTS done(file VARCHAR PRIMARY KEY, rows_kept INTEGER);
"""


def read_rows(zip_path, table):
    """Yield one dict per battery row of `table`. AEMO files mix header rows (I)
    and data rows (D), so column names are taken from the latest header."""
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            header = None
            with z.open(name) as f:
                for line in f:
                    if line.startswith(b"I,"):
                        cols = next(csv.reader([line.decode()]))
                        header = cols if cols[2] == table else None
                    elif header and line.startswith(b"D,") and b"MREHA" in line:
                        row = dict(zip(header, next(csv.reader(io.StringIO(line.decode())))))
                        if row.get("DUID", row.get("FPP_UNITID")) in UNITS:
                            yield row


def num(text):
    return float(text) if text not in ("", None) else None


def ts(text):
    return text.replace("/", "-")


def convert(table, r):
    if table == "UNIT_SCADA":
        return (ts(r["SETTLEMENTDATE"]), r["DUID"], num(r["SCADAVALUE"]))
    if table == "UNIT_SOLUTION":
        if r["INTERVENTION"] not in ("0", "0.0"):
            return None
        return (ts(r["SETTLEMENTDATE"]), r["DUID"], num(r["INITIALMW"]), num(r["TOTALCLEARED"]),
                num(r["AVAILABILITY"]), num(r.get("INITIAL_ENERGY_STORAGE")))
    return (ts(r["MEASUREMENT_DATETIME"]), ts(r["INTERVAL_DATETIME"]), r["FPP_UNITID"],
            num(r["MEASURED_MW"]), num(r["SCHEDULED_MW"]), int(num(r["MW_QUALITY_FLAG"]) or 0))


def fetch(job):
    """Runs in a worker process: download one zip, filter it, delete it."""
    url, table, target = job
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "file.zip"
        urllib.request.urlretrieve(url, path)
        rows = [c for r in read_rows(path, table) if (c := convert(table, r))]
    return job, rows


def file_name(url):
    return url.rsplit("/", 1)[1].replace("%23", "#")


def store(con, job, rows):
    """Only the main process writes, because DuckDB allows one writer."""
    url, _, target = job
    con.execute("BEGIN")
    if rows:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "rows.csv"
            with open(out, "w", newline="") as f:
                csv.writer(f).writerows(rows)
            con.execute(f"INSERT INTO {target} SELECT * FROM "
                        "read_csv(?, header=false, all_varchar=true)", [str(out)])
    con.execute("INSERT INTO done VALUES (?, ?)", [file_name(url), len(rows)])
    con.execute("COMMIT")
    print(f"{file_name(url)}: kept {len(rows)} rows", flush=True)


def run(con, jobs):
    finished = {r[0] for r in con.execute("SELECT file FROM done").fetchall()}
    jobs = [j for j in jobs if file_name(j[0]) not in finished]
    with ProcessPoolExecutor(WORKERS) as pool:
        for future in as_completed([pool.submit(fetch, j) for j in jobs]):
            store(con, *future.result())


def history(first, last):
    y, m = map(int, first.split("-"))
    while f"{y}-{m:02d}" <= last:
        folder = (f"{BASE}/Data_Archive/Wholesale_Electricity/MMSDM/{y}/MMSDM_{y}_{m:02d}"
                  "/MMSDM_Historical_Data_SQLLoader/DATA/PUBLIC_ARCHIVE%23")
        tail = f"%23FILE01%23{y}{m:02d}010000.zip"
        yield folder + "DISPATCH_UNIT_SCADA" + tail, "UNIT_SCADA", "scada5"
        yield folder + "DISPATCHLOAD" + tail, "UNIT_SOLUTION", "load5"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def fast(days):
    folder = f"{BASE}/Reports/Current/FPPDAILY/"
    page = urllib.request.urlopen(folder).read().decode()
    # Each day is split in two files: 4 am to 4 pm, and ("_2_") 4 pm to 4 am.
    for part in (r"PUBLIC_NEXT_DAY_FPPMW_\d{8}_\d+\.zip",
                 r"PUBLIC_NEXT_DAY_FPPMW_2_\d{14}_\d+\.zip"):
        for name in sorted(set(re.findall(part, page)))[-days:]:
            yield folder + name, "UNIT_MW", "fast4"


if __name__ == "__main__":
    DB.parent.mkdir(exist_ok=True)
    con = duckdb.connect(str(DB))
    con.execute(SCHEMA)
    if sys.argv[1] == "history":
        run(con, history(sys.argv[2], sys.argv[3]))
    else:
        run(con, fast(int(sys.argv[2])))
