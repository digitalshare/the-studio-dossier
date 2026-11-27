"""EDITOR TEST DOUBLE, never part of the product: one real lite search against the mock, then
fixed made-up fields, so the API layer can be exercised with ready builds."""
import asyncio, json, os, urllib.request
import uvicorn
from dossier.app import create_app
from dossier.research import Citation, Finding, ResearchResult

NAMES = {"windrush-bakery.test": "Windrush Bakery Ltd", "mosaic-freight.test": "Mosaic Freight Pty Ltd"}


def search(domain):
    req = urllib.request.Request(os.environ["NIMBLE_BASE_URL"] + "/v2/search",
                                 data=json.dumps({"query": domain, "search_depth": "lite", "max_results": 10}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status == 200
    except OSError:
        return False


class Fake:
    async def research(self, domain, record_spend):
        if not await asyncio.get_running_loop().run_in_executor(None, search, domain):
            return ResearchResult(succeeded=False)
        record_spend(1)
        name = NAMES.get(domain, domain.split(".")[0].replace("-", " ").title() + " Inc.")
        cite = (Citation(url=f"https://{domain}/about", excerpt=f"{name} test excerpt.", provider="nimble"),)
        values = {"legal_name": name, "hq_city": "Z\u00fcrich", "ceo": "Dana Ruiz", "founded_year": 2014,
                  "funding_total": 12000000}
        return ResearchResult(True, {k: Finding(v, cite) for k, v in values.items()})


uvicorn.run(create_app(Fake()), host="0.0.0.0", port=8080, log_level="warning", access_log=False)
