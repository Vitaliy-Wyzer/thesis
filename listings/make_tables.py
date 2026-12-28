#!/usr/bin/env python3
"""Generuje tabele LaTeX z wynikow pomiarow.

Uzycie:  python3 make_tables.py [katalog_wyjsciowy]
Dla kazdego scenariusza powstaja dwa pliki:
  tab-<klucz>.tex  - podsumowanie (srednia, min, maks, CV, p95, roznica vs HOST)
  raw-<klucz>.tex  - wyniki surowe wszystkich serii pomiarowych (do zalacznika 6)
Podsumowania sa odczytywane z summary.txt. Jezeli plik nie istnieje,
sa obliczane z results.csv z wykorzystaniem odchylenia standardowego
z proby.
"""
import csv
import statistics
import sys
from pathlib import Path

RESULTS = Path.home() / "thesis-bench" / "results"
OUT = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else Path.home() / "thesis-bench" / "generated"

# (klucz, katalog wynikow, opis do podpisu tabeli)
SCENARIOS = [
    ("rw-1m", "20261117-223002",
     r"\texttt{oltp\_read\_write}, zbi\'or podstawowy (8$\times$1\,000\,000 wierszy)"),
    ("ro-1m", "oltp_read_only-20261117-233022",
     r"\texttt{oltp\_read\_only}, zbi\'or podstawowy (8$\times$1\,000\,000 wierszy)"),
    ("rw-big", "sbtest_big-oltp_read_write-20261119-123912",
     r"\texttt{oltp\_read\_write}, zbi\'or du\.zy (8$\times$4\,000\,000 wierszy), rozk\l ad \texttt{special}"),
    ("ro-big-special", "sbtest_big-oltp_read_only-20261119-132638",
     r"\texttt{oltp\_read\_only}, zbi\'or du\.zy (8$\times$4\,000\,000 wierszy), rozk\l ad \texttt{special}"),
    ("ro-big-uniform", "sbtest_big-oltp_read_only-uniform-20261119-163747",
     r"\texttt{oltp\_read\_only}, zbi\'or du\.zy (8$\times$4\,000\,000 wierszy), rozk\l ad \texttt{uniform}"),
]

VARIANTS = [
    ("host", "HOST"),
    ("kvm", "KVM"),
    ("lxc", "LXC"),
    ("docker", "Docker"),
    ("dockernet", r"Docker (sie\'c hosta)"),
]
NAMES = [v for v, _ in VARIANTS]


def pl(text):
    """Polskie znaki w podpisach zapisane przez makra sa wygodne tylko w
    skrypcie; w pliku .tex wstawiamy zwykle znaki UTF-8."""
    table = {
        r"\'o": "ó", r"\.z": "ż", r"\l ": "ł", r"\'c": "ć",
    }
    for k, v in table.items():
        text = text.replace(k, v)
    return text


def num(x, nd=1, sign=False):
    s = f"{x:.{nd}f}"
    ip, _, fp = s.partition(".")
    if len(ip.lstrip("-")) > 4:  # grupowanie tysiecy od 5 cyfr
        neg = ip.startswith("-")
        ip = ip.lstrip("-")
        ip = r"\,".join([ip[max(i - 3, 0):i] for i in range(len(ip), 0, -3)][::-1])
        ip = ("-" if neg else "") + ip
    s = ip + ("," + fp if fp else "")
    if s.startswith("-"):
        s = r"\textminus{}" + s[1:]
    elif sign and x > 0:
        s = "+" + s
    return s


def read_rows(folder):
    rows = []
    with open(folder / "results.csv", newline="") as f:
        for r in csv.DictReader(f):
            rows.append({
                "variant": r["variant"], "round": int(r["round"]),
                "tps": float(r["tps"]), "qps": float(r["qps"]),
                "p95": float(r["p95_ms"]), "avg": float(r["avg_ms"]),
                "temp": r["temp_c"],
            })
    return rows


def summary_from_file(folder):
    p = folder / "summary.txt"
    if not p.exists():
        return None
    out = {}
    for line in p.read_text().splitlines():
        t = line.split()
        if len(t) >= 8 and t[0] in NAMES:
            try:
                out[t[0]] = dict(runs=int(t[1]), mean=float(t[2]), mn=float(t[3]),
                                 mx=float(t[4]), cv=float(t[5]), p95=float(t[6]),
                                 diff=float(t[7]))
            except ValueError:
                pass
    return out or None


def summary_from_rows(rows):
    out = {}
    for v in NAMES:
        r = [x for x in rows if x["variant"] == v]
        if not r:
            continue
        tps = [x["tps"] for x in r]
        m = statistics.fmean(tps)
        out[v] = dict(runs=len(r), mean=m, mn=min(tps), mx=max(tps),
                      cv=(statistics.stdev(tps) if len(tps) > 1 else 0.0) / m * 100,
                      p95=statistics.fmean(x["p95"] for x in r), diff=0.0)
    if "host" in out:
        h = out["host"]["mean"]
        for v in out:
            out[v]["diff"] = (out[v]["mean"] - h) / h * 100
    return out


def summary_table(key, caption, s):
    L = [
        r"\begin{table}[H]",
        r"  \centering",
        r"  \footnotesize",
        r"  \setlength{\tabcolsep}{4pt}",
        rf"  \caption{{Podsumowanie wyników: {caption}}}",
        rf"  \label{{tab:wyn-{key}}}",
        r"  \begin{tabular}{@{}lrrrrrrr@{}}",
        r"    \toprule",
        r"    Wariant & Liczba serii & TPS śr. & TPS min. & TPS maks. & CV [\%] & p95 [ms] & Różn. [\%] \\",
        r"    \midrule",
    ]
    for v, label in VARIANTS:
        if v not in s:
            print(f"  UWAGA: brak wariantu {v} w scenariuszu {key}")
            continue
        d = s[v]
        L.append("    " + " & ".join([
            pl(label), str(d["runs"]), num(d["mean"]), num(d["mn"]), num(d["mx"]),
            num(d["cv"]), num(d["p95"], 2), "--" if v == "host" else num(d["diff"], 1, True),
        ]) + r" \\")
    L += [r"    \bottomrule", r"  \end{tabular}", r"\end{table}", ""]
    return "\n".join(L)


def raw_table(key, caption, rows):
    L = [
        r"\begin{table}[H]",
        r"  \centering",
        r"  \footnotesize",
        r"  \setlength{\tabcolsep}{4pt}",
        rf"  \caption{{Wyniki surowe: {caption}}}",
        rf"  \label{{tab:raw-{key}}}",
        r"  \begin{tabular}{@{}lrrrrrr@{}}",
        r"    \toprule",
        r"    Wariant & Seria Pomiarowa & TPS & QPS & p95 [ms] & śr. [ms] & T [$^{\circ}$C] \\",
        r"    \midrule",
    ]
    order = {v: i for i, v in enumerate(NAMES)}
    for r in sorted(rows, key=lambda x: (order.get(x["variant"], 99), x["round"])):
        label = dict(VARIANTS).get(r["variant"], r["variant"])
        L.append("    " + " & ".join([
            pl(label), str(r["round"]), num(r["tps"], 2), num(r["qps"], 2),
            num(r["p95"], 2), num(r["avg"], 2), r["temp"],
        ]) + r" \\")
    L += [r"    \bottomrule", r"  \end{tabular}", r"\end{table}", ""]
    return "\n".join(L)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for key, folder, caption in SCENARIOS:
        d = RESULTS / folder
        if not (d / "results.csv").exists():
            print(f"POMINIETO {key}: brak {d}/results.csv")
            continue
        caption = pl(caption)
        rows = read_rows(d)
        s = summary_from_file(d)
        src = "summary.txt"
        if s is None:
            s, src = summary_from_rows(rows), "results.csv (obliczone)"
        (OUT / f"tab-{key}.tex").write_text(summary_table(key, caption, s), encoding="utf-8")
        (OUT / f"raw-{key}.tex").write_text(raw_table(key, caption, rows), encoding="utf-8")
        print(f"{key}: OK ({src}), serii pomiarowych w CSV: {len(rows)}")
    print(f"Zapisano w: {OUT}")


if __name__ == "__main__":
    main()