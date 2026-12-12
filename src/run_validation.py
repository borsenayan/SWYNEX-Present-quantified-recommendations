"""Run the validation cases and write validation/validation-results.csv.

Observed values come from really running recommendations.py. Expected values come from
plain csv module maths, from the Task 02 reference file or from hand calculated numbers.
A case passes only when observed equals expected.
"""
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "src" / "recommendations.py"
CLEAN = ROOT / "data" / "input" / "retail_sales_clean.csv"
TASK02 = ROOT / "data" / "input" / "task02_kpi_and_reconciliation.csv"
VAL, INPUTS, EVID = ROOT / "validation", ROOT / "validation" / "test_inputs", ROOT / "validation" / "evidence"
HEADER = "order_id,date,region,category,quantity,unit_price,unit_cost,returned\n"


def run(inp, out, *extra):
    p = subprocess.run([sys.executable, str(SCRIPT), "--input", str(inp), "--output", str(out), *extra],
                       capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def write(name, body):
    INPUTS.mkdir(parents=True, exist_ok=True)
    p = INPUTS / name
    p.write_text(body)
    return p


def evidence(name, *parts):
    EVID.mkdir(parents=True, exist_ok=True)
    (EVID / name).write_text("\n".join(str(x) for x in parts) + "\n")


def independent_impacts():
    """Recompute the three impacts with plain Python (no pandas) from the clean file."""
    data = rows(CLEAN)
    cat, seg, reg = {}, {}, {}
    ns = gp = 0.0
    for r in data:
        q, p, c = int(r["quantity"]), float(r["unit_price"]), float(r["unit_cost"])
        if r["returned"] == "0":
            ns += q * p; gp += q * (p - c)
            cat.setdefault(r["category"], [0.0, 0.0]); cat[r["category"]][0] += q * p; cat[r["category"]][1] += q * (p - c)
            seg.setdefault((r["category"], p), [0.0, 0.0]); seg[(r["category"], p)][0] += q * p; seg[(r["category"], p)][1] += q * (p - c)
        else:
            reg[r["region"]] = reg.get(r["region"], 0.0) + q * (p - c)
    m = gp / ns
    low = min(cat, key=lambda k: cat[k][1] / cat[k][0])
    price = 0.02 * cat[low][0]
    segment = sum((m - v[1] / v[0]) * v[0] for v in seg.values() if v[1] / v[0] < 0.32)
    returns = 0.30 * max(reg.values())
    return ns, gp, {"PRICE": price, "SEGMENT": segment, "RETURNS": returns}


def main():
    res, tmp = [], Path(tempfile.mkdtemp())

    # T01 normal input: baseline matches Task 02 and impacts match independent maths and order
    ns, gp, imp = independent_impacts()
    t2 = {r["metric"]: r["value"] for r in rows(TASK02)}
    code, so, se = run(CLEAN, tmp / "t01")
    rec = rows(tmp / "t01" / "recommendations_ranked.csv")
    base = {r["metric"]: r["value"] for r in rows(tmp / "t01" / "baseline_kpis.csv")}
    order = sorted(imp, key=lambda k: -imp[k])
    keyed = {"Raise": "PRICE", "Lift": "SEGMENT", "Cut": "RETURNS"}
    got_order = [keyed[r["improvement"].split()[0]] for r in rec]
    exp = (f"exit 0; net sales {float(t2['net_sales_total']):.2f} and gross profit {float(t2['gross_profit_total']):.2f} match Task 02; "
           f"ranking {' > '.join(order)}; impacts " + ", ".join(f"{k} {imp[k]:.2f}" for k in order))
    obs = (f"exit {code}; net sales {float(base['net_sales']):.2f} and gross profit {float(base['gross_profit']):.2f} match Task 02; "
           f"ranking {' > '.join(got_order)}; impacts " + ", ".join(f"{keyed[r['improvement'].split()[0]]} {float(r['estimated_gp_impact']):.2f}" for r in rec))
    evidence("T01_normal_input.txt", so, se, (tmp / "t01" / "recommendations_ranked.csv").read_text())
    res.append(("T01", "Normal input (Task 1 clean file): baseline matches Task 02 and ranking matches independent maths", exp, obs, exp == obs,
                "validation/evidence/T01_normal_input.txt"))

    # T02 missing input
    code, so, se = run(tmp / "none.csv", tmp / "t02")
    exp = "exit 2; message 'Input file not found'; output folder created: False"
    obs = f"exit {code}; message '{'Input file not found' if 'Input file not found' in se else se.strip()}'; output folder created: {(tmp / 't02').exists()}"
    evidence("T02_missing_input.txt", code, so, se)
    res.append(("T02", "Missing input file", exp, obs, exp == obs, "validation/evidence/T02_missing_input.txt"))

    # T03 empty input
    code, so, se = run(write("synthetic_empty_file.csv", ""), tmp / "t03")
    exp = "exit 2; message 'Input file is empty'; output folder created: False"
    obs = f"exit {code}; message '{'Input file is empty' if 'Input file is empty' in se else se.strip()}'; output folder created: {(tmp / 't03').exists()}"
    evidence("T03_empty_file.txt", code, so, se)
    res.append(("T03", "Empty input file (0 bytes)", exp, obs, exp == obs, "validation/evidence/T03_empty_file.txt"))

    # T04 constraint violation: assumptions outside the allowed range are refused
    cases = [("--price-uplift", "0.5", "price_uplift must be above 0 and at most 0.20"),
             ("--return-reduction", "1.5", "return_reduction must be above 0 and at most 1")]
    lines, ok = [], True
    for flag, val, msg in cases:
        code, so, se = run(CLEAN, tmp / "t04", flag, val)
        hit = code == 2 and msg in se and not (tmp / "t04").exists()
        ok &= hit
        lines.append(f"{flag} {val}: exit {code}; {'message found' if msg in se else 'message missing'}")
    exp = "both out of range assumptions refused with exit 2 and the right message; nothing written"
    obs = exp if ok else "; ".join(lines)
    evidence("T04_assumption_out_of_range.txt", *lines)
    res.append(("T04", "Constraint violation (price uplift 0.5 and return reduction 1.5)", exp, obs, ok,
                "validation/evidence/T04_assumption_out_of_range.txt"))

    # T05 bad rows are excluded and reported
    p = write("synthetic_bad_rows.csv", HEADER + (
        "SYN-1,2026-01-05,North,Office,2,100,60,0\n"
        "SYN-2,2026-01-06,East,Home,-3,100,60,0\n"
        "SYN-3,2026-01-07,West,Home,2,,60,0\n"
        "SYN-4,2026-13-09,South,Office,2,100,60,0\n"
        "SYN-1,2026-01-05,North,Office,2,100,60,0\n"))
    code, so, se = run(p, tmp / "t05")
    ex = {f"{r['order_id']}@{r['input_row']}": r["exclusion_reason"] for r in rows(tmp / "t05" / "excluded_rows.csv")}
    want = {"SYN-2@2": "invalid_quantity", "SYN-3@3": "missing_or_invalid_price", "SYN-4@4": "invalid_date",
            "SYN-1@5": "missing_or_duplicate_order_id"}
    exp = "4 rows excluded (" + ", ".join(f"{a} {b}" for a, b in want.items()) + "); 1 valid row used"
    obs = f"{len(ex)} rows excluded (" + ", ".join(f"{a} {b}" for a, b in ex.items()) + f"); {so.split('used ')[1].split()[0]} valid row used"
    evidence("T05_bad_rows.txt", so, se, (tmp / "t05" / "excluded_rows.csv").read_text())
    res.append(("T05", "Bad rows excluded and reported", exp, obs, exp == obs, "validation/evidence/T05_bad_rows.txt"))

    # T06 hand calculated dataset (answers worked out on paper)
    p = write("synthetic_hand_calculation.csv", HEADER + (
        "H1,2026-01-05,North,Office,2,100,60,0\n"    # sold: sales 200 cost 120
        "H2,2026-01-06,North,Office,5,100,70,0\n"    # sold: sales 500 cost 350
        "H3,2026-01-07,South,Home,1,200,150,0\n"     # sold: sales 200 cost 150 (25% margin)
        "H4,2026-01-08,South,Home,3,200,140,1\n"     # returned: potential profit 180
        "H5,2026-01-09,East,Office,3,100,65,1\n"))   # returned: potential profit 105
    code, so, se = run(p, tmp / "t06")
    rec = {r["rank"]: r for r in rows(tmp / "t06" / "recommendations_ranked.csv")}
    exp = ("rank 1 Cut South returns by 30% 54.00; rank 2 Lift 1 weak category and price tier segments to the 31.1% average margin 12.22; "
           "rank 3 Raise Home prices by 2% 4.00")
    obs = "; ".join(f"rank {k} {rec[k]['improvement']} {float(rec[k]['estimated_gp_impact']):.2f}" for k in sorted(rec))
    evidence("T06_hand_calculation.txt", so, se, (tmp / "t06" / "recommendations_ranked.csv").read_text())
    res.append(("T06", "Hand calculated dataset (impacts and ranking worked out on paper)", exp, obs, exp == obs,
                "validation/evidence/T06_hand_calculation.txt"))

    # T07 header only file: no crash and no recommendations
    code, so, se = run(write("synthetic_header_only.csv", HEADER), tmp / "t07")
    n_rec = len(rows(tmp / "t07" / "recommendations_ranked.csv"))
    exp = "exit 0; 0 recommendations; message 'No valid sales rows'"
    obs = f"exit {code}; {n_rec} recommendations; message '{'No valid sales rows' if 'No valid sales rows' in so else so.strip()}'"
    evidence("T07_header_only.txt", so, se)
    res.append(("T07", "Header only file (no data)", exp, obs, exp == obs, "validation/evidence/T07_header_only.txt"))

    VAL.mkdir(parents=True, exist_ok=True)
    with open(VAL / "validation-results.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["test_id", "test_case", "expected", "observed", "pass_fail", "evidence"])
        for tid, case, e, o, ok, ev in res:
            w.writerow([tid, case, e, o, "PASS" if ok else "FAIL", ev])
    for r in res:
        print(r[0], "PASS" if r[4] else "FAIL")
    return 0 if all(r[4] for r in res) else 1


if __name__ == "__main__":
    sys.exit(main())
