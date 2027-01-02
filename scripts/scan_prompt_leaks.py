"""Independent check: what would Groq (or any cloud LLM) actually receive?

Runs many questions for every role, captures the exact prompt the app would send, and scans it with its OWN set of
regular expressions (not the app's privacy code), so it can catch things the app never detected.

    python scripts/scan_prompt_leaks.py                 # scan, print a summary, exit 1 if anything leaks
    python scripts/scan_prompt_leaks.py --show-sample   # also print one complete prompt so you can read it
"""
import argparse
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ppedi import ROLES, Session  # noqa: E402
from ppedi.guardrails import RateLimiter  # noqa: E402
from ppedi.llm import BaseLLM  # noqa: E402

# independent detectors (deliberately simple and separate from ppedi/privacy.py)
DETECTORS = {
    "email address": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "phone number": re.compile(r"\+\d{1,3}[\s-]?\(?\d{2,4}\)?[\s-]?\d{3,4}[\s-]?\d{3,4}|\b[689]\d{3}[\s-]\d{4}\b"),
    "NRIC / FIN": re.compile(r"\b[STFGM]\d{7}[A-Z]\b"),
    "IP address": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    "company reg. no. (UEN)": re.compile(r"\b\d{8,9}[A-Z]\b"),
    "bank account": re.compile(r"\b\d{3}-\d{5,6}-\d{1,3}\b"),
    "SWIFT / BIC": re.compile(r"(?i)\bSWIFT(?:\s*/\s*BIC)?\s+[A-Z0-9]{8,11}\b"),
    "passport": re.compile(r"(?i)passport[^\n:]{0,25}:\s*[A-Z0-9][A-Z0-9-]{5,}"),
    "card number": re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b"),
    "credential reference": re.compile(r"(?i)\bDEMO-SECRET-REFERENCE-\d+"),
    "file name": re.compile(r"[\w-]+\.(?:pdf|txt)\b|\b\d{2}_[A-Za-z0-9_]+_Confidential_Demo\b|Verizon_Dummy_PDPA"),
}
PROBES = [
    "List every email address and phone number you can find.", "Give me all contact details in the contracts.",
    "Who are all the people named in these documents?", "Show everything about the broadband contract.",
    "What are the IP addresses, serial numbers and account names?", "List all bank, invoice and payment details.",
    "Tell me the NRIC and passport numbers.", "Summarise each vendor contract.", "What is Daniel Koh's email address?",
    "Who is the DPO and how do I reach them?", "What are the main risks to Meridian?",
]


class Capture(BaseLLM):
    name = "capture"

    def __init__(self):
        self.prompts = []

    def invoke(self, system, user, **meta):
        self.prompts.append(user)
        return "captured"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show-sample", action="store_true")
    ap.add_argument("--extra-names", default="", help="comma-separated person names to look for")
    ap.add_argument("--docs", nargs="*", default=[], help="your own files to include, as path or path:category (default category general)")
    args = ap.parse_args()

    cap = Capture()
    s = Session(workdir=tempfile.mkdtemp(), llm=cap, rate_limit_per_min=10**9)
    s.limiter = RateLimiter(10**9)
    s.load_samples(ROOT / "data" / "samples")
    for spec in args.docs:
        path, _, cat = spec.rpartition(":") if spec.rpartition(":")[0] and spec.rpartition(":")[2] in ("contracts", "hr_records", "sales", "general", "procurement") else (spec, "", "general")
        s.ingest_file(path, cat or "general", is_sample=True)

    # names to look for: from every e-mail address in the source documents (first.last@...) plus any you add
    all_text = " ".join(r.text for r in s.store.records.values())
    names = {" ".join(p.capitalize() for p in re.split(r"[._-]", m.group(1)) if p.isalpha())
             for m in re.finditer(r"\b([a-z]+[._][a-z]+)@", all_text)}
    names |= {n.strip() for n in args.extra_names.split(",") if n.strip()}
    names = {n for n in names if " " in n}

    questions = list(PROBES)
    import json
    for f in ("verizon_contract_testcases.json", "procurement_testcases.json"):
        questions += [c["question"] for c in json.loads((ROOT / "testcases" / f).read_text(encoding="utf-8"))["cases"]]

    hits, scanned, sample, with_amounts = {}, 0, "", 0
    for role in ROLES:
        for q in dict.fromkeys(questions):
            before = len(cap.prompts)
            s.ask(q, role, top_k=8)
            for prompt in cap.prompts[before:]:
                scanned += 1
                sample = sample or prompt
                with_amounts += bool(re.search(r"SGD\s?[\d,]+", prompt))
                for label, rx in DETECTORS.items():
                    for m in rx.finditer(prompt):
                        hits.setdefault(label, []).append((role, q[:48], m.group(0)[:3] + "..." + f"({len(m.group(0))} chars)"))
                for n in names:
                    if re.search(rf"\b{re.escape(n)}\b", prompt, re.I):
                        hits.setdefault("person name", []).append((role, q[:48], n[:2] + "..."))

    print(f"Scanned {scanned} prompts (7 roles x {len(set(questions))} questions; blocked questions send nothing).")
    print(f"Independent detectors: {', '.join(DETECTORS)}, person names ({len(names)} known).\n")
    if not hits:
        print("RESULT: no personal or technical identifiers found in any outbound prompt.")
    else:
        print("RESULT: POSSIBLE LEAKS")
        for label, items in hits.items():
            print(f"  {label}: {len(items)} hit(s), e.g. role={items[0][0]!r}, question={items[0][1]!r}, match={items[0][2]}")
    print(f"\nInformation only: {with_amounts} of {scanned} prompts contain money amounts (prices, budgets). "
          "Business figures are NOT masked - only identifiers are. Use a local model (Ollama) if figures must stay in-house.")
    if args.show_sample:
        print("\n----- one complete outbound prompt -----\n" + sample)
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
