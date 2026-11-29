"""Stage 4 event evidence; ownership changes are not board control."""
from .backtest import stamp

LEVELS = {
    "stake_disclosure": "stake_change",
    "market_purchase": "stake_change",
    "block_trade_plan": "planned_block_no_open_market_demand",
    "block_trade_completed": "completed_block_no_open_market_demand",
    "holding_purpose_change": "intent_change",
    "tender_offer_open": "eligible_public_offer",
    "tender_offer_closed": "public_offer_closed",
    "shareholder_proposal": "board_contest_evidence",
    "director_vote_result": "votes_observed",
}


def governance_context(rows, cutoff):
    out=[]
    for row in rows:
        seen, event = stamp(row["available_at"]),stamp(row["event_at"])
        kind,source=row["kind"],row["source"]
        if event>seen or kind not in LEVELS or not isinstance(source,str) or not source.strip():
            raise ValueError("Governance evidence requires dates, known kind, and source")
        if seen<=cutoff:
            out.append({"kind":kind,"meaning":LEVELS[kind],"source":source,
                        "available_at":seen.isoformat(),"event_at":event.isoformat()})
    return sorted(out,key=lambda x:(x["event_at"],x["available_at"]))
