"""What does the local model add? Asks it for every field that the rules did not find on the kept test papers, and for the expense category of 24 purchases.

    python scripts/quality_ai.py          (uses the model that is set up on this PC; takes minutes)
"""
import gzip
import json
import tempfile
import time
from datetime import date
from pathlib import Path

import quality
from PIL import Image

from ai_core.core import Core
from ai_core.errors import AIError
from invoicelantern import ocr, page
from invoicelantern.ai import Ask
from invoicelantern.tray import Tray

# made together with the program, so not independent
BOUGHT = [("Harlow & Finch Ltd", "A4 copier paper; lever arch files", "Office supplies"), ("Quillmere Logistics Ltd", "Pallet delivery; tail-lift surcharge", "Freight and delivery"), ("Pellbrook Design", "Autumn catalogue, layout and corrections", "Marketing and design"), ("Harlow Fuel Station", "Diesel 41.87 litres", "Vehicle costs"),
          ("Dunmere Water", "Water supply, 1 September to 30 November", "Utilities"), ("Nimbrel Cloud", "Team plan, 12 users, monthly", "IT and software"), ("Quenby, Aldous & Firth", "Negotiation of lease terms", "Professional fees"), ("Ferndale Electrical", "Replace distribution board; electrician, hours", "Repairs and maintenance"),
          ("Blue Door Cleaning", "Weekly office clean, November", "Cleaning and hygiene"), ("Ashcombe Lodge Hotel", "Two nights, single room, breakfast", "Travel and accommodation"), ("Northmere Packaging Ltd", "Paper cups 12 oz; lids", "Goods for resale"), ("Redfield Safety Training", "Emergency first aid course, 6 learners", "Staff welfare and training"),
          ("Millbrook Insurance Brokers", "Employers' liability, annual premium", "Insurance"), ("Dunmere Estates", "Rent for unit 4, December quarter", "Rent"), ("Larch & Linnet Books", "Journal of retail law, yearly subscription", "Subscriptions and books"), ("Kestrel Plant Hire", "Hire of forklift, 5 days", "Equipment hire"),
          ("Fell Telecom", "Broadband and 8 mobile lines", "Telephone and internet"), ("The Copper Kettle", "Lunch for four, meeting with customer", "Meetings and entertaining"), ("A1 Tool Centre", "Cordless drill; safety gloves", "Tools and small equipment"), ("Dunmere Card Services", "Card processing fees, November", "Bank and payment charges"),
          ("Harbour Print", "5,000 leaflets, full colour", "Marketing and design"), ("Wexcliffe Taxis", "Airport transfer", "Travel and accommodation"), ("Vale Garage", "Service and two tyres, van", "Vehicle costs"), ("Ashcombe Skips", "8 yard skip, waste collection", "Cleaning and hygiene")]


def main() -> None:
    core = Core("invoicelantern")
    core.autostart()
    Tray.load_samples = lambda self: None
    tray = Tray(Path(tempfile.mkdtemp()))
    ask = Ask(core, tray)
    count = {"right": 0, "wrong": 0, "rightly nothing": 0, "not found": 0}
    papers, seconds = 0, 0.
    for kept in sorted((Path(__file__).resolve().parents[1] / "tests" / "papers").glob("*.json.gz")):
        data = json.loads(gzip.decompress(kept.read_bytes()))
        for name, want in data["labels"].items():
            pid = tray.add(name if name.endswith(".pdf") else name + ".pdf", b"%PDF-")
            pages = [quality.unpack(p) for p in data["papers"][name]]
            for p in pages:
                p.image = Image.new("L", p.image.size)
            tray._keep(pid, pages, None)
            for _ in range(120):
                try:
                    t = time.time()
                    e = ask.find(pid)
                    break
                except AIError as exc:
                    if exc.code not in ("model_loading", "no_model"):          # it is being started
                        raise
                    time.sleep(1)
            if not e["asked"]:
                continue
            papers, seconds = papers + 1, seconds + time.time() - t
            for k in e["asked"]:
                got, wish = (e["found"].get(k) or {}).get("value"), want.get("vat_no" if k == "reg_no" else k)
                kind = ("rightly nothing" if wish is None else "not found") if got is None else "right" if quality.same(k, got, wish) else "wrong"
                count[kind] += 1
                print(f"{kept.name[0]} {name} {k}: {kind}  got {got!r}  want {wish!r}", flush=True)
    hits, t = 0, time.time()
    for firm, items, want in BOUGHT:
        page_ = ocr.Line(firm, 1., (0, 0, 100, 20), [])
        pid = tray.add("x.pdf", b"%PDF-")
        tray._keep(pid, [page.Page(Image.new("L", (1000, 1400)), [page_], "text")], None)
        tray.change(pid, {"issuer": {"value": firm}, **{f"item.{n}": {"value": {"name": x}} for n, x in enumerate(items.split("; "))}}, [])
        got = ask.account(pid)["account"]
        hits += got == want
        print(f"category {firm}: {got}" + ("" if got == want else f"  want {want}"), flush=True)
    core.close()
    print(f"categories right {hits} of {len(BOUGHT)}, {(time.time() - t) / len(BOUGHT):.1f} s each")
    print(papers, "papers,", count, f"{seconds / max(1, papers):.0f} s per paper", date.today())


if __name__ == "__main__":
    main()
