"""Probe whether Centene BH carve-out trading partner BYRKI accepts the
same Ambetter member ID that IMJGY rejected (AAA-72)."""
import asyncio
from datetime import date
from app.services.stedi_service import stedi_service


async def main():
    cases = [
        ("IMJGY", "Centene Medical / Ambetter"),
        ("BYRKI", "Centene Behavioral Health carve-out"),
    ]
    for payer, label in cases:
        try:
            req, resp = await stedi_service.check_eligibility(
                payer_id=payer,
                member_id="127865949",
                first_name="SHEILA",
                last_name="ERWIN",
                date_of_birth=date(1977, 3, 1),
                gender=None,
                service_type_codes=["30", "MH", "AJ"],
                subscriber_relationship="self",
                provider_name="Maple Moon Recovery",
                provider_npi="1184384786",
            )
            errs = (resp or {}).get("errors", []) or []
            bi = (resp or {}).get("benefitsInformation") or []
            print(f"\n=== payer={payer} ({label})")
            print(f"   errors={[(e.get('code'), e.get('description')) for e in errs]}")
            print(f"   benefits_total={len(bi)}")
            for b in bi[:6]:
                stcs = b.get("serviceTypeCodes") or "-"
                print(f"   code={b.get('code')} STCs={stcs} name={b.get('name')!r}")
        except Exception as e:
            print(f"\n=== payer={payer}  EXCEPTION: {e!r}")


if __name__ == "__main__":
    asyncio.run(main())
