"""Rank three margin improvements and estimate their gross profit impact.

Input : Task 1 clean rows (8 fields, synthetic practice data).
Output: ranked recommendations, baseline KPIs and segment margins (CSV files).

OBSERVED values come straight from the data. SCENARIO values depend on the
assumptions below and are illustrations, not forecasts or guarantees.

Improvements (all measured as extra gross profit):
  PRICE    raise prices by PRICE_UPLIFT on the lowest margin category (volume unchanged)
  RETURNS  cut returns by RETURN_REDUCTION in the region that loses the most gross profit
           to returns (recovered orders are kept at their normal margin)
  SEGMENT  lift every category x price tier segment with margin below WEAK_MARGIN up to the
           overall margin (through supplier cost or discount control, net sales unchanged)

Usage:
    python src/recommendations.py --input data/input/retail_sales_clean.csv --output output
Exit code 2 means a missing or empty input file or an assumption outside its allowed range.
"""
import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

FIELDS = ["order_id", "date", "region", "category", "quantity", "unit_price", "unit_cost", "returned"]
DOWNSIDE_VOLUME_LOSS = 0.03


class InputError(Exception):
    pass


def valid_date(text):
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(text).strip()):
        return False
    try:
        datetime.strptime(str(text).strip(), "%Y-%m-%d")
        return True
    except ValueError:
        return False


def num(x):
    try:
        return float(str(x).strip())
    except ValueError:
        return None


def load(path):
    path = Path(path)
    if not path.exists():
        raise InputError(f"Input file not found: {path}")
    if path.stat().st_size == 0:
        raise InputError(f"Input file is empty (0 bytes): {path}")
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in FIELDS if c not in df.columns]
    if missing:
        raise InputError(f"Input file is missing required columns: {missing}")
    keep, excluded, seen = [], [], set()
    for pos, r in enumerate(df[FIELDS].itertuples(index=False), start=1):
        why = []
        if not str(r.order_id).strip() or str(r.order_id).strip() in seen:
            why.append("missing_or_duplicate_order_id")
        if not valid_date(r.date):
            why.append("invalid_date")
        p, q, c = num(r.unit_price), num(r.quantity), num(r.unit_cost)
        if p is None or p <= 0:
            why.append("missing_or_invalid_price")
        if q is None or q <= 0 or q != int(q):
            why.append("invalid_quantity")
        if c is None or c < 0:
            why.append("invalid_unit_cost")
        if str(r.returned).strip() not in {"0", "1"}:
            why.append("invalid_returned_flag")
        if not str(r.region).strip() or not str(r.category).strip():
            why.append("missing_region_or_category")
        if why:
            excluded.append({"input_row": pos, **r._asdict(), "exclusion_reason": ";".join(why)})
        else:
            seen.add(str(r.order_id).strip())
            keep.append({"order_id": str(r.order_id).strip(), "date": str(r.date).strip(),
                         "region": str(r.region).strip(), "category": str(r.category).strip(),
                         "quantity": int(q), "unit_price": p, "unit_cost": c, "returned": int(str(r.returned).strip())})
    return pd.DataFrame(keep, columns=FIELDS), pd.DataFrame(excluded, columns=["input_row"] + FIELDS + ["exclusion_reason"]), len(df)


def measures(d):
    d = d.copy()
    sold = d["returned"] == 0
    d["ns"] = (d["quantity"] * d["unit_price"]).where(sold, 0.0)
    d["cost"] = (d["quantity"] * d["unit_cost"]).where(sold, 0.0)
    d["gp"] = d["ns"] - d["cost"]
    d["ret_ns"] = (d["quantity"] * d["unit_price"]).where(~sold, 0.0)
    d["ret_gp"] = (d["quantity"] * (d["unit_price"] - d["unit_cost"])).where(~sold, 0.0)
    return d


def analyse(d, price_uplift, return_reduction, weak_margin):
    ns, cost, gp = float(d.ns.sum()), float(d.cost.sum()), float(d.gp.sum())
    base = {"net_sales": ns, "cost": cost, "gross_profit": gp, "margin": gp / ns if ns else None,
            "valid_transactions": len(d), "returned_transactions": int(d.returned.sum())}
    if not len(d) or ns <= 0:
        return base, [], pd.DataFrame()
    m = base["margin"]
    out = []

    # PRICE: lowest margin category
    cat = d.groupby("category")[["ns", "gp"]].sum()
    cat["margin"] = cat.gp / cat.ns
    cat = cat[cat.ns > 0].sort_values(["margin"], kind="stable")
    c = cat.index[0]
    c_ns, c_cost, c_gp = cat.loc[c, "ns"], cat.loc[c, "ns"] - cat.loc[c, "gp"], cat.loc[c, "gp"]
    imp = price_uplift * c_ns
    down = (1 + price_uplift) * c_ns * (1 - DOWNSIDE_VOLUME_LOSS) - c_cost * (1 - DOWNSIDE_VOLUME_LOSS) - c_gp
    brk = 1 - c_gp / ((1 + price_uplift) * c_ns - c_cost)
    out.append(dict(key="PRICE", improvement=f"Raise {c} prices by {price_uplift:.0%}",
                    decision="Approve a small price test on the lowest margin category",
                    observed=f"{c} has the lowest margin at {cat.loc[c, 'margin']:.1%} on net sales of {c_ns:,.0f}",
                    assumption=f"Volume stays the same after the {price_uplift:.0%} price rise; cost per unit is unchanged",
                    impact=imp, ns_gain=imp,
                    downside=f"{down:+,.2f} if volume falls {DOWNSIDE_VOLUME_LOSS:.0%}; break even at {brk:.1%} volume loss",
                    downside_impact=down))

    # SEGMENT: category x price tier below the weak margin line
    seg = d.groupby(["category", "unit_price"])[["ns", "gp"]].sum().reset_index()
    seg["margin"] = seg.gp / seg.ns.where(seg.ns > 0)
    weak = seg[(seg.ns > 0) & (seg.margin < weak_margin)].copy()
    weak["gap_gp"] = (m - weak.margin) * weak.ns
    imp_s = float(weak.gap_gp.sum())
    names = ", ".join(f"{r.category} at {r.unit_price:g} ({r.margin:.1%})" for r in weak.itertuples())
    out.append(dict(key="SEGMENT", improvement=f"Lift {len(weak)} weak category and price tier segments to the {m:.1%} average margin",
                    decision="Review supplier cost and discounts on the weakest segments",
                    observed=(f"{len(weak)} segments sit below {weak_margin:.0%} margin: {names}" if len(weak) else f"No segment sits below {weak_margin:.0%} margin"),
                    assumption="Gap is closed through supplier cost or discount control; net sales do not change",
                    impact=imp_s, ns_gain=0.0,
                    downside=f"{imp_s / 2:+,.2f} if only half of the gap is closed", downside_impact=imp_s / 2))

    # RETURNS: region that loses the most gross profit to returns
    reg = d.groupby("region")[["ret_gp", "ret_ns", "returned"]].sum()
    reg["n"] = d.groupby("region").size()
    reg = reg.sort_values("ret_gp", ascending=False, kind="stable")
    r = reg.index[0]
    imp_r = return_reduction * reg.loc[r, "ret_gp"]
    out.append(dict(key="RETURNS", improvement=f"Cut {r} returns by {return_reduction:.0%}",
                    decision=f"Fund a returns reduction plan for the {r} region",
                    observed=(f"{r} returns hold {reg.loc[r, 'ret_gp']:,.2f} of potential gross profit "
                              f"({reg.loc[r, 'returned']:.0f} of {reg.loc[r, 'n']:.0f} orders, {reg.loc[r, 'returned'] / reg.loc[r, 'n']:.1%} return rate)"),
                    assumption=f"{return_reduction:.0%} of returned orders are kept instead and earn their normal margin",
                    impact=imp_r, ns_gain=return_reduction * reg.loc[r, "ret_ns"],
                    downside=f"{imp_r / 2:+,.2f} if only half of that reduction is achieved", downside_impact=imp_r / 2))

    out.sort(key=lambda x: -x["impact"])
    for i, o in enumerate(out, start=1):
        o["rank"] = i
        o["share_of_gp"] = o["impact"] / gp
        o["margin_after"] = (gp + o["impact"]) / (ns + o["ns_gain"])
    return base, out, seg


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--input", required=True)
    p.add_argument("--output", default="output")
    p.add_argument("--price-uplift", type=float, default=0.02)
    p.add_argument("--return-reduction", type=float, default=0.30)
    p.add_argument("--weak-margin", type=float, default=0.32)
    a = p.parse_args(argv)
    try:
        if not 0 < a.price_uplift <= 0.20:
            raise InputError(f"price_uplift must be above 0 and at most 0.20 (got {a.price_uplift})")
        if not 0 < a.return_reduction <= 1:
            raise InputError(f"return_reduction must be above 0 and at most 1 (got {a.return_reduction})")
        if not 0 < a.weak_margin < 1:
            raise InputError(f"weak_margin must be between 0 and 1 (got {a.weak_margin})")
        d, excluded, n_in = load(a.input)
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    d = measures(d)
    base, recs, seg = analyse(d, a.price_uplift, a.return_reduction, a.weak_margin)
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    cols = ["rank", "improvement", "decision_supported", "observed_basis", "assumption",
            "estimated_gp_impact", "share_of_current_gp_pct", "margin_before_pct", "margin_after_pct",
            "downside_case", "downside_gp_impact"]
    rows = [[o["rank"], o["improvement"], o["decision"], o["observed"], o["assumption"], round(o["impact"], 2),
             round(o["share_of_gp"] * 100, 2), round(base["margin"] * 100, 2), round(o["margin_after"] * 100, 2),
             o["downside"], round(o["downside_impact"], 2)] for o in recs]
    pd.DataFrame(rows, columns=cols).to_csv(out / "recommendations_ranked.csv", index=False, lineterminator="\n")
    kpi = [("rows_read", str(n_in)), ("rows_excluded", str(len(excluded))),
           ("valid_rows_used", str(base["valid_transactions"])), ("returned_valid_rows", str(base["returned_transactions"])),
           ("net_sales", f"{base['net_sales']:.2f}"), ("cost", f"{base['cost']:.2f}"),
           ("gross_profit", f"{base['gross_profit']:.2f}"),
           ("gross_margin_pct", "N/A" if base["margin"] is None else f"{base['margin'] * 100:.2f}"),
           ("simple_sum_of_three_impacts_may_overlap", f"{sum(o['impact'] for o in recs):.2f}")]
    pd.DataFrame(kpi, columns=["metric", "value"]).to_csv(out / "baseline_kpis.csv", index=False, lineterminator="\n")
    if len(seg):
        seg.round(4).to_csv(out / "segment_margins.csv", index=False, lineterminator="\n")
    excluded.to_csv(out / "excluded_rows.csv", index=False, lineterminator="\n")
    print(f"rows read {n_in}; excluded {len(excluded)}; used {base['valid_transactions']}")
    for o in recs:
        print(f"{o['rank']}. {o['improvement']}: estimated gross profit impact {o['impact']:,.2f}")
    if not recs:
        print("No valid sales rows, so no recommendations were produced.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
