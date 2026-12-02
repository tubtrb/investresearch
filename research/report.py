"""Build one read-only point-in-time research snapshot. Does not fetch or trade."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .staged import Screen
from .paper import replay
from .breakout import study
from .tactical import RULE_VERSION, evaluate, check_entry_window

LABELS = ("rates","fx","volatility","credit")


def risk_lights(macro):
    rows={x["key"]:x for xs in (macro or {}).get("groups",{}).values() for x in xs}
    # Display heuristics. Rising USDKRW represents a weakening won.
    rules={"rates":("US10Y",4.75,5.0),"fx":("USDKRW",.5,1.0),
           "volatility":("VIX",22,35),"credit":("HY_OAS",3.5,4.5)}
    votes={}
    for label,(key,watch,stress) in rules.items():
        row=rows.get(key,{})
        if row.get("status")!="ok":
            votes[label]={"light":"unknown","reference":key,"row":row or None}
            continue
        val=row["change"] if label=="fx" else row["current"]["value"]
        votes[label]={"light":"stress" if val>=stress else "watch" if val>=watch else "normal",
                      "reference":key,"row":row}
    categories=[v["light"] for v in votes.values()]
    light=("unknown" if "unknown" in categories else "stress" if categories.count("stress")>=2
           else "watch" if any(x in ("watch","stress") for x in categories) else "normal")
    return {"mode":"display_heuristics_not_probability","light":light,"axes":votes}


def core_context(ticket):
    # Consume independently confirmed inputs rather than guessing unobserved
    # price structure, directional flow, costs, or holdings.
    market, flow = ticket.get("index_structure"), ticket.get("stock_foreign_flow")
    price_ok, deposit_ok = ticket.get("net_exit_nonloss"), ticket.get("price_band_reached")
    if market=="breakout_holds" and flow=="holds":
        return "defer_reduction"
    if not price_ok or not deposit_ok:
        return "wait"
    if market=="rejected" and flow=="weaker":
        return "review_tranche"
    return "wait"


def build(payload):
    staged=Screen(payload["research"]).run()
    paper=[]
    for case in payload.get("registered_paper",[]):
        # Validated rules are supplied from their separate preregistration.
        paper.append({"case_id":case["case_id"],"alternative":case["alternative"],
                      **replay(case["sessions"],case["bars"],case["ticket"],case["cutoff"])})
    result = {"schema_version":1,"research_version":RULE_VERSION,"mode":"research_only","cutoff":staged["cutoff"],
            "stages":staged,"macro_lights":risk_lights(staged["global_macro"]),
            "core":{"status":core_context(payload.get("core",{}))},
            "paper_cases":paper,
            "breakout":study(payload["breakout"]) if "breakout" in payload else None}
    if "tactical" in payload:
        result["core"]["tactical"] = evaluate(
            payload["tactical"], staged["cutoff"], staged["evaluated_close_at"])
    if "entry_window_checks" in payload:
        result["entry_window_checks"] = [
            {"case_id": item["case_id"], **check_entry_window(
                item["sessions"], item["first_confirmation"], item["entry_end"])}
            for item in payload["entry_window_checks"]
        ]
    return result


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--input",required=True,type=Path)
    cli.add_argument("--output",type=Path)
    args=cli.parse_args()
    report=json.dumps(build(json.loads(args.input.read_text(encoding="utf-8-sig"))),
                      ensure_ascii=False,indent=2,allow_nan=False)+"\n"
    if args.output:
        temp=args.output.with_suffix(args.output.suffix+".tmp")
        temp.write_text(report,encoding="utf-8")
        temp.replace(args.output)
    else:
        print(report,end="")


if __name__=="__main__":
    main()
