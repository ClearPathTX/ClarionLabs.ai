"""One-shot probe: does unbundling STCs yield richer 271s from BCBS IL?

Re-fires the same patient/policy used in check 504fd045-... with each STC
individually so we can see whether the thin Active+admin response is a
property of the bundle or of the payer/plan.
"""
import asyncio
from datetime import date
from app.services.stedi_service import stedi_service
from app.db.session import SessionLocal
from app.models.sqlalchemy_models import BenEligibilityCheck


STCS = ["30", "MH", "AI", "AJ", "AK", "A4", "A6", "A8", "BH", "BJ", "88"]


async def run_one(codes, sub, prov):
    try:
        req, resp = await stedi_service.check_eligibility(
            payer_id="DTQAZ",
            member_id=sub["memberId"],
            first_name=sub["firstName"],
            last_name=sub["lastName"],
            date_of_birth=date(1997, 2, 22),
            gender="M",
            service_type_codes=codes,
            subscriber_relationship="self",
            provider_name=prov.get("organizationName"),
            provider_npi=prov.get("npi"),
        )
        bi = (resp or {}).get("benefitsInformation", []) or []
        rich = [b for b in bi if b.get("serviceTypeCodes")]
        return codes, len(bi), len(rich), bi
    except Exception as e:
        return codes, -1, -1, repr(e)


async def main():
    db = SessionLocal()
    c = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == "504fd045-dca8-4c29-94be-23bf70e3a70b").first()
    rq = c.request_payload or {}
    sub = rq["subscriber"]
    prov = rq.get("provider") or {}

    cases = [["30", "MH", "AJ"]] + [[code] for code in STCS]
    for codes in cases:
        codes, total, rich_n, bi = await run_one(codes, sub, prov)
        print(f"\n=== STCs sent: {codes}  →  benefits_total={total}  benefits_with_STC={rich_n}")
        if isinstance(bi, list):
            for b in bi[:10]:
                stcs = b.get("serviceTypeCodes") or "-"
                amt = b.get("benefitAmount")
                pct = b.get("benefitPercent")
                net = b.get("inPlanNetworkIndicatorCode") or "-"
                print(f"   code={b.get('code')} STCs={stcs} net={net} amt={amt} pct={pct} name={b.get('name')!r}")
        else:
            print(f"  ERROR: {bi}")


if __name__ == "__main__":
    asyncio.run(main())
