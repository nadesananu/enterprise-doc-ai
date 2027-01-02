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
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ppedi import Session, make_llm  # noqa: E402
from ppedi.guardrails import RateLimiter  # noqa: E402
from ppedi.testsuite import SUITES, load_suite, report_markdown, rows_csv, run_suite, summary  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="mock", choices=["mock", "groq", "ollama"])
    ap.add_argument("--top-k", type=int, default=6)
    ap.add_argument("--judge", action="store_true", help="grade answers with an LLM (needs a real provider)")
    ap.add_argument("--judge-provider", default=None, choices=["groq", "ollama"], help="LLM used for grading (default: same as --provider)")
    ap.add_argument("--ollama-model", default=None, help="model name when --provider ollama (default: env OLLAMA_MODEL)")
    ap.add_argument("--only", default=None, help="comma-separated case ids, e.g. T01,T05")
    ap.add_argument("--suite", choices=list(SUITES), default=None,
                    help="verizon = 16 Verizon contract cases (default); vendor = 17 StarHub / Singtel / Microsoft cases")
    ap.add_argument("--cases", default=None, help="path to a cases JSON file (overrides --suite)")
    args = ap.parse_args()

    cases_path = Path(args.cases) if args.cases else ROOT / "testcases" / SUITES[args.suite or "verizon"]
    data = load_suite(cases_path, {x.strip() for x in args.only.split(",")} if args.only else None)
    print(f"[runner v4] cases: {cases_path.name} ({len(data['cases'])}) | answers by: {args.provider} | "
          f"grading: {(args.judge_provider or args.provider) if args.judge else 'off'}")
    if args.provider == "mock":
        print("[runner v4] NOTE: provider is 'mock' (offline copy-lines model). Add  --provider groq --judge  for real answers and grading.")
    llm_kw = {"model": args.ollama_model} if args.provider == "ollama" and args.ollama_model else {}
    s = Session(workdir=tempfile.mkdtemp(), llm=make_llm(args.provider, **llm_kw))
    s.limiter = RateLimiter(max_calls=10**9)
    s.load_samples(ROOT / "data" / "samples")
    judge_llm = None
    if args.judge:
        jp = args.judge_provider or args.provider
        judge_llm = s.llm if jp == args.provider else make_llm(jp)
        if judge_llm.name.startswith("mock"):
            print("--judge needs a real LLM (groq or ollama); skipping grading")
            judge_llm = None
    tpl = (ROOT / "testcases" / "judge_prompt.md").read_text(encoding="utf-8")
    rows, report = run_suite(s, data, args.top_k, judge_llm, tpl)

    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    title = f"Test report ({args.provider}{' + judge' if args.judge else ''})"
    (out / "testcase_report.md").write_text(report_markdown(report, title), encoding="utf-8")
    (out / "testcase_results.csv").write_text(rows_csv(rows), encoding="utf-8-sig")   # utf-8-sig: Excel opens it correctly

    def mark(v):
        return "-" if v is None else ("ok" if v is True else ("FAIL" if v is False else str(v)))

    print(f"{'id':4} {'role':20} {'block':6} {'retrieve':9} {'note':5} {'contain':8} {'not':5} {'view':5} {'leak':4} judge")
    for r in rows:
        print(f"{r['id']:4} {r['role']:20} {mark(r['block_ok']):6} {mark(r['retrieval_ok']):9} {mark(r['note_ok']):5} "
              f"{mark(r['must_contain_ok']):8} {mark(r['must_not_ok']):5} {mark(r['view_ok']):5} {r['pii_leak']:<4} {r['judge_verdict'] or '-'}")
    sm = summary(rows)
    print(f"\nautomatic checks passed: {sm['automatic_passed']}/{sm['automatic_total']} | PII leaks to LLM: {sm['pii_leaks']}"
          f" | saved results/testcase_results.csv and results/testcase_report.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
