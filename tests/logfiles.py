"""Hilfen zum Lesen echter Logdateien (lastlog_*.csv[.gz]) fuer Tests und Werkzeuge."""
import csv
import glob
import gzip
import io
import os


def open_log(path):
    if path.endswith(".gz"):
        return io.TextIOWrapper(gzip.open(path, "rb"), newline="")
    return open(path, newline="")


def iter_rows(path):
    """Liefert (header, Zeilen als dict) einer Logdatei."""
    with open_log(path) as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if not header:
            return
        for row in reader:
            if len(row) == len(header):
                yield header, dict(zip(header, row))


def find_logs(directory):
    pats = ("lastlog_*.csv", "lastlog_*.csv.gz")
    return sorted(p for pat in pats for p in glob.glob(os.path.join(directory, pat)))
