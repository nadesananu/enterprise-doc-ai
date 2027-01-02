"""Run every test case in testcases/verizon_contract_testcases.json against the pipeline.

    python scripts/run_testcases.py                       # offline: mock LLM, checks retrieval / RBAC / redaction rules
    python scripts/run_testcases.py --provider groq        # real answers (needs GROQ_API_KEY)
    python scripts/run_testcases.py --provider groq --judge  # + LLM grading with testcases/judge_prompt.md
    python scripts/run_testcases.py --provider ollama --ollama-model llama3.1:8b --judge --judge-provider groq
        # answers from a local model, graded by a stronger/faster cloud model (sees only questions + sanitized answers)

Automatic checks (no LLM needed): retrieval evidence in the retrieved chunks, expected blocks, hard-redaction note,
must_contain / must_not strings, and no raw PII sent to the LLM. Answer QUALITY is graded by --judge or by hand.
"""
import argparse
import csv
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ppedi import Session, make_llm  # noqa: E402
from ppedi.guardrails import RateLimiter  # noqa: E402


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", t.replace("\u2019", "'").replace("\u2018", "'").lower())


def judge(llm, template: str, case: dict, answer: str) -> dict:
    prompt = template.format(role=case["role"], question=case["question"],
                             key_facts="\n".join(f"- {k}" for k in case["key_facts"]),
                             must_not=", ".join(case["must_not"]) or "(none)", tip=case.get("tip") or "(none)",
                             answer=answer)
    raw = llm.invoke("You are a strict grader. Reply with JSON only.", prompt, question=prompt, context=[])
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        return json.loads(m.group(0)) if m else {"score": None, "verdict": "UNPARSEABLE", "comment": raw[:120]}
    except json.JSONDecodeError:
        return {"score": None, "verdict": "UNPARSEABLE", "comment": raw[:120]}


def _view_ok(s, a, c):
    """For cases with view_contains: the role can open the hard-redacted block on screen and finds the value there."""
    need = c.get("view_contains")
    if not need:
        return None
    text = ""
    for r in a.redacted_available:
        try:
            text += " ".join(b["text"] for b in s.view_redacted(r["chunk_id"], c["role"]))
        except PermissionError:
            pass
    return all(x in text for x in need)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="mock", choices=["mock", "groq", "ollama"])
    ap.add_argument("--top-k", type=int, default=6)
    ap.add_argument("--judge", action="store_true", help="grade answers with an LLM (needs a real provider)")
    ap.add_argument("--judge-provider", default=None, choices=["groq", "ollama"], help="LLM used for grading (default: same as --provider)")
    ap.add_argument("--ollama-model", default=None, help="model name when --provider ollama (default: env OLLAMA_MODEL)")
    ap.add_argument("--only", default=None, help="comma-separated case ids, e.g. T01,T05")
    ap.add_argument("--suite", choices=["verizon", "vendor"], default=None,
                    help="verizon = 16 Verizon contract cases (default); vendor = 17 StarHub / Singtel / Microsoft cases")
    ap.add_argument("--cases", default=None, help="path to a cases JSON file (overrides --suite)")
    args = ap.parse_args()

    suites = {"verizon": "verizon_contract_testcases.json", "vendor": "procurement_testcases.json"}
    cases_path = Path(args.cases) if args.cases else ROOT / "testcases" / suites[args.suite or "verizon"]
    data = json.loads(cases_path.read_text(encoding="utf-8"))
    if args.only:
        wanted = {x.strip() for x in args.only.split(",")}
        data["cases"] = [c for c in data["cases"] if c["id"] in wanted]
    print(f"[runner v3] cases: {cases_path.name} ({len(data['cases'])}) | answers by: {args.provider} | "
          f"grading: {(args.judge_provider or args.provider) if args.judge else 'off'}")
    if args.provider == "mock":
        print("[runner v3] NOTE: provider is 'mock' (offline copy-lines model). Add  --provider groq --judge  for real answers and grading.")
    llm_kw = {"model": args.ollama_model} if args.provider == "ollama" and args.ollama_model else {}
    s = Session(workdir=tempfile.mkdtemp(), llm=make_llm(args.provider, **llm_kw))
    s.limiter = RateLimiter(max_calls=10**9)
    s.load_samples(ROOT / "data" / "samples")
    judge_tpl = (ROOT / "testcases" / "judge_prompt.md").read_text(encoding="utf-8")
    judge_llm = None
    if args.judge:
        jp = args.judge_provider or args.provider
        judge_llm = s.llm if jp == args.provider else make_llm(jp)
        if judge_llm.name.startswith("mock"):
            print("--judge needs a real LLM (groq or ollama); skipping grading")
            judge_llm = None
    rows, report = [], []
    for c in data["cases"]:
        doc = c["doc"] if "doc" in c else data.get("document")
        a = s.ask(c["question"], c["role"], doc_ids=[doc] if doc else None, top_k=c.get("top_k", args.top_k))
        raw = norm(" ".join(s.store.records[r["chunk_id"]].text for r in a.retrieved))
        final = norm(a.final_answer)
        final_nc = final.replace(",", "")
        ev = c["retrieval_evidence"]
        r = {
            "id": c["id"], "role": c["role"], "level": c["level"], "blocked": a.blocked,
            "block_ok": a.blocked == bool(c.get("expect_blocked")),
            "retrieval_ok": all(norm(e) in raw for e in ev) if ev else None,
            # the mock LLM cannot compose answers or say "not found", so answer-text checks need a real provider
            "note_ok": (any(c["expect_note"] in n for n in a.notes)
                        if c.get("expect_note") and args.provider != "mock" else None),
            "must_contain_ok": (all(norm(m).replace(",", "") in final_nc for m in c["must_contain"])
                                if c["must_contain"] and args.provider != "mock" else None),
            "must_not_ok": not any(norm(m) in final for m in c["must_not"]) if c["must_not"] else None,
            "view_ok": _view_ok(s, a, c),
            "pii_leak": len(s.vault.leaks_in(a.sent_to_llm)) if a.sent_to_llm else 0,
            "judge_score": None, "judge_verdict": None,
        }
        report.append({"id": c["id"], "role": c["role"], "level": c["level"], "question": c["question"],
                       "answer": a.block_reason if a.blocked else a.final_answer, "notes": a.notes + a.warnings,
                       "sources": [x["citation"] for x in a.sources if x["cited"]] or [x["citation"] for x in a.sources[:2]],
                       "expected": c["key_facts"], "row": r})
        if judge_llm is not None and not a.blocked:
            j = judge(judge_llm, judge_tpl, c, a.final_answer)
            r["judge_score"], r["judge_verdict"] = j.get("score"), j.get("verdict")
        rows.append(r)

    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    lines = [f"# Test report ({args.provider}{' + judge' if args.judge else ''})", ""]
    for e in report:
        r = e["row"]
        checks = ", ".join(f"{k}={'ok' if v is True else 'FAIL' if v is False else v}" for k, v in r.items()
                           if k in ("block_ok", "retrieval_ok", "note_ok", "must_contain_ok", "must_not_ok", "view_ok", "pii_leak", "judge_verdict", "judge_score") and v is not None)
        lines += [f"## {e['id']} - {e['level']}  ({e['role']})", f"**Question:** {e['question']}", "", f"**Answer:** {e['answer']}", ""]
        if e["notes"]:
            lines += ["**Notes:** " + " | ".join(e["notes"]), ""]
        lines += ["**Sources:** " + ("; ".join(e["sources"]) or "none"), "", "**Expected:**"] + [f"- {k}" for k in e["expected"]]
        lines += ["", f"**Automatic checks:** {checks}", "", "---", ""]
    (out / "testcase_report.md").write_text("\n".join(lines), encoding="utf-8")
    cols = list(rows[0])
    with open(out / "testcase_results.csv", "w", newline="", encoding="utf-8-sig") as fh:   # utf-8-sig: Excel opens it correctly
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

    def mark(v):
        return "-" if v is None else ("ok" if v is True else ("FAIL" if v is False else str(v)))

    print(f"{'id':4} {'role':20} {'block':6} {'retrieve':9} {'note':5} {'contain':8} {'not':5} {'view':5} {'leak':4} judge")
    for r in rows:
        print(f"{r['id']:4} {r['role']:20} {mark(r['block_ok']):6} {mark(r['retrieval_ok']):9} {mark(r['note_ok']):5} "
              f"{mark(r['must_contain_ok']):8} {mark(r['must_not_ok']):5} {mark(r['view_ok']):5} {r['pii_leak']:<4} {r['judge_verdict'] or '-'}")
    checks = [r[k] for r in rows for k in ("block_ok", "retrieval_ok", "note_ok", "must_not_ok", "view_ok") if r[k] is not None]
    print(f"\nautomatic checks passed: {sum(bool(x) for x in checks)}/{len(checks)} | PII leaks to LLM: {sum(r['pii_leak'] for r in rows)}"
          f" | saved results/testcase_results.csv and results/testcase_report.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
