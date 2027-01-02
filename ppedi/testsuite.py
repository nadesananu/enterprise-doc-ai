"""Run the JSON test suites (testcases/*.json) against a live Session. Used by scripts/run_testcases.py and by the app's Test tab."""
from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Callable, Optional

from .guardrails import RateLimiter

SUITES = {"verizon": "verizon_contract_testcases.json", "vendor": "procurement_testcases.json"}
CHECK_KEYS = ("block_ok", "retrieval_ok", "note_ok", "must_not_ok", "view_ok")


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", t.replace("\u2019", "'").replace("\u2018", "'").lower())


def load_suite(path: Path, only: Optional[set] = None) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if only:
        data["cases"] = [c for c in data["cases"] if c["id"] in only]
    return data


def judge(llm, template: str, case: dict, answer: str) -> dict:
    prompt = template.format(role=case["role"], question=case["question"],
                             key_facts="\n".join(f"- {k}" for k in case["key_facts"]),
                             must_not=", ".join(case["must_not"]) or "(none)", tip=case.get("tip") or "(none)", answer=answer)
    raw = llm.invoke("You are a strict grader. Reply with JSON only.", prompt, question=prompt, context=[])
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        return json.loads(m.group(0)) if m else {"score": None, "verdict": "UNPARSEABLE", "comment": raw[:120]}
    except json.JSONDecodeError:
        return {"score": None, "verdict": "UNPARSEABLE", "comment": raw[:120]}


def _view_ok(s, a, c):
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


def run_suite(s, data: dict, top_k: int = 6, judge_llm=None, judge_template: str = "",
              progress: Optional[Callable[[int, int, str], None]] = None) -> tuple[list, list]:
    """Ask every case as its role on session `s` (its current LLM answers). Returns (rows, report)."""
    is_mock = getattr(s.llm, "name", "").startswith("mock")
    saved, s.limiter = s.limiter, RateLimiter(max_calls=10**9)     # a benchmark must not throttle itself
    rows, report = [], []
    try:
        for i, c in enumerate(data["cases"], 1):
            if progress:
                progress(i - 1, len(data["cases"]), f"{c['id']}: {c['question'][:60]}")
            doc = c["doc"] if "doc" in c else data.get("document")
            a = s.ask(c["question"], c["role"], doc_ids=[doc] if doc else None, top_k=c.get("top_k", top_k))
            raw = norm(" ".join(s.store.records[r["chunk_id"]].text for r in a.retrieved))
            final = norm(a.final_answer)
            ev = c["retrieval_evidence"]
            r = {
                "id": c["id"], "role": c["role"], "level": c["level"], "blocked": a.blocked,
                "block_ok": a.blocked == bool(c.get("expect_blocked")),
                "retrieval_ok": all(norm(e) in raw for e in ev) if ev else None,
                "note_ok": (any(c["expect_note"] in n for n in a.notes) if c.get("expect_note") and not is_mock else None),
                "must_contain_ok": (all(norm(m).replace(",", "") in final.replace(",", "") for m in c["must_contain"])
                                    if c["must_contain"] and not is_mock else None),
                "must_not_ok": not any(norm(m) in final for m in c["must_not"]) if c["must_not"] else None,
                "view_ok": _view_ok(s, a, c),
                "pii_leak": len(s.vault.leaks_in(a.sent_to_llm)) if a.sent_to_llm else 0,
                "judge_score": None, "judge_verdict": None,
            }
            if judge_llm is not None and not a.blocked:
                j = judge(judge_llm, judge_template, c, a.final_answer)
                r["judge_score"], r["judge_verdict"] = j.get("score"), j.get("verdict")
            rows.append(r)
            report.append({"id": c["id"], "role": c["role"], "level": c["level"], "question": c["question"],
                           "answer": a.block_reason if a.blocked else a.final_answer, "notes": a.notes + a.warnings,
                           "sources": [x["citation"] for x in a.sources if x["cited"]] or [x["citation"] for x in a.sources[:2]],
                           "expected": c["key_facts"], "row": r})
        if progress:
            progress(len(rows), len(rows), "done")
    finally:
        s.limiter = saved
    return rows, report


def summary(rows: list) -> dict:
    checks = [r[k] for r in rows for k in CHECK_KEYS if r[k] is not None]
    scores = [r["judge_score"] for r in rows if isinstance(r["judge_score"], (int, float))]
    return {"automatic_passed": sum(bool(x) for x in checks), "automatic_total": len(checks),
            "pii_leaks": sum(r["pii_leak"] for r in rows),
            "judge_avg": round(sum(scores) / len(scores), 2) if scores else None, "judged": len(scores)}


def report_markdown(report: list, title: str) -> str:
    lines = [f"# {title}", ""]
    for e in report:
        r = e["row"]
        checks = ", ".join(f"{k}={'ok' if v is True else 'FAIL' if v is False else v}" for k, v in r.items()
                           if k in ("block_ok", "retrieval_ok", "note_ok", "must_contain_ok", "must_not_ok", "view_ok", "pii_leak",
                                    "judge_verdict", "judge_score") and v is not None)
        lines += [f"## {e['id']} - {e['level']}  ({e['role']})", f"**Question:** {e['question']}", "", f"**Answer:** {e['answer']}", ""]
        if e["notes"]:
            lines += ["**Notes:** " + " | ".join(e["notes"]), ""]
        lines += ["**Sources:** " + ("; ".join(e["sources"]) or "none"), "", "**Expected:**"] + [f"- {k}" for k in e["expected"]]
        lines += ["", f"**Automatic checks:** {checks}", "", "---", ""]
    return "\n".join(lines)


def rows_csv(rows: list) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()
