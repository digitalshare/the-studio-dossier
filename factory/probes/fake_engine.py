"""EDITOR TEST DOUBLE, never part of the product: one real lite search against the mock, then
fixed made-up fields, so the API layer can be exercised with ready builds.

Timing domains make no mock call, to test the service's own build deadline (S1-123/124):
  sleep-150.test    succeeds after 150 s        never-ends.test     one success, then never returns
  never-answers.test  never returns, no success
Follows the engine interface of revision 6a47548 (a BuildJob).
"""
import asyncio, json, os, urllib.request
import uvicorn
from dossier.app import create_app
from dossier.research import Citation, Finding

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


def fields(domain):
    name = NAMES.get(domain, domain.split(".")[0].replace("-", " ").title() + " Inc.")
    cite = (Citation(url=f"https://{domain}/about", excerpt=f"{name} test excerpt.", provider="nimble"),)
    values = {"legal_name": name, "hq_city": "Zürich", "ceo": "Dana Ruiz", "founded_year": 2014,
              "funding_total": 12000000}
    return {k: Finding(v, cite) for k, v in values.items()}


class Fake:
    async def research(self, job):
        if job.domain == "never-answers.test":
            await asyncio.sleep(10 ** 6)
        if job.domain in ("sleep-150.test", "never-ends.test"):
            job.record_spend(1)
            job.succeeded, job.fields = True, fields(job.domain)
            await asyncio.sleep(150 if job.domain == "sleep-150.test" else 10 ** 6)
            return job.result()
        if await asyncio.get_running_loop().run_in_executor(None, search, job.domain):
            job.record_spend(1)
            job.succeeded, job.fields = True, fields(job.domain)
        return job.result()


uvicorn.run(create_app(Fake()), host="0.0.0.0", port=8080, log_level="warning", access_log=False)
