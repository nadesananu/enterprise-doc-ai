# PPEDI - Privacy-Preserving Enterprise Document Intelligence

RAG over private documents with role-based access control (RBAC), PII/PDPA protection and a tamper-evident audit trail.
The LLM only ever sees **sanitized** text; real values are restored locally, per role.

```
Upload -> extract/clean -> heading-aware chunks -> RBAC stamping -> per-session index
Query  -> 1 guardrails -> 2 local rewrite -> 3 RBAC + doc pre-filter -> 4 BM25+vectors (RRF) -> rerank
       -> 5 redact + pseudonymize (AES-256-GCM vault) -> 6 LLM (mock/Groq/Ollama)
       -> 7 role-checked re-hydration -> 8 hash-chained audit log
```

## Quick start (Google Colab)
1. Zip this folder as `ppedi_project.zip` (or push it to GitHub).
2. Open `notebooks/00_setup_and_smoke_test.ipynb` in Colab, run the bootstrap cell, upload the zip when asked
   (or replace that cell with `!git clone <your repo> /content/ppedi_project`).
3. Add `GROQ_API_KEY` under **Secrets** (key icon) if you want real LLM answers; `COHERE_API_KEY` is optional.
4. Run 00 -> 05 in order. Everything works with `PROVIDER = "mock"` and no keys.

## Quick start (local)
```bash
pip install -r requirements.txt && python -m spacy download en_core_web_sm
python tests/test_core.py          # 16 offline tests
streamlit run app.py
```

## Sources in answers
Every answer shows where it comes from: file name, PDF page, line range and clause numbers (text files: real line numbers), plus a short excerpt. Excerpts are re-hydrated with the same role rules as the answer, so a role that cannot see real names or e-mails sees placeholders there too. Line numbers count the text lines extracted from the page and may differ slightly from your PDF viewer's wrapping; search the quoted words to jump to the exact spot.

## Using Ollama (local models)
1. **Local PC (simplest, nothing leaves your machine):** install Ollama, `ollama pull llama3.1:8b`, run `streamlit run app.py`, then choose **LLM = ollama** under *Model and retrieval* and pick the model from the list (it reads your installed models).
2. **Deployed app (Streamlit Cloud) + Colab GPU:** run `notebooks/06_ollama_server_on_colab.ipynb`, then put `OLLAMA_BASE_URL` and `OLLAMA_MODEL` in the app's Secrets. The tunnel is public and has no password: treat the URL as secret and stop the notebook when done.
3. **Your own server:** run Ollama there, put it behind HTTPS and authentication, and set `OLLAMA_BASE_URL`.
Notes: 7-8B models or larger are recommended (3B models struggle with analysis questions); the client asks for an 8192-token context (`OLLAMA_NUM_CTX` to change) because Ollama's small default silently truncates the retrieved context. Free-text server URLs are disabled in the deployed UI (`PPEDI_ALLOW_CUSTOM_OLLAMA_URL=1` enables them) so visitors cannot make your app call arbitrary addresses.

## Verifying what the cloud model receives
* In the app: **What was sent to the LLM (sanitized)** under each answer shows the exact prompt.
* `python scripts/scan_prompt_leaks.py [--show-sample] [--docs my.pdf:contracts]` asks hundreds of questions as every role, captures the prompts and scans them
  with its own, independent detectors (e-mail, phone, NRIC, IP, UEN, bank, passport, names, file names). Exit code 1 means a leak.
* `PPEDI_WIRE_LOG=1` makes the Groq client append every request (exactly as handed to the client) to `results/wire_log.jsonl`.
* Masking covers identifiers, not business figures: prices, budgets and dates are sent to Groq. Use Ollama to keep those in-house.

## Test cases
`testcases/` holds 16 questions about the Verizon sample contract (`verizon_contract_testcases.*`) and 17 about the five vendor contracts (`procurement_testcases.*`: roles, section-level access, cross-document questions) with expected answers (`verizon_contract_testcases.md` / `.json`), a grading prompt (`PROMPT_grade_all_cases.md`) and a single-case judge template (`judge_prompt.md`). `python scripts/run_testcases.py [--provider groq --judge]` runs them all and writes `results/testcase_results.csv`.

## Layout
| Path | Purpose |
|---|---|
| `ppedi/chunking.py` | PDF/TXT extraction, header/footer + wrapped-email cleanup, heading-aware 1100/200 chunking |
| `ppedi/store.py` | ChromaDB store (+ dependency-free fallback), RBAC `allow_<role>` stamping, SQLite registry |
| `ppedi/retrieval.py` | Local query rewrite, BM25, RRF, rerankers (proximity / FlashRank / BGE / Cohere) |
| `ppedi/privacy.py` | Hard redaction, pseudonyms, coreference, AES-256-GCM vault, re-hydration |
| `ppedi/guardrails.py` | Rate limit, prompt-injection patterns, unauthorized-category intent |
| `ppedi/llm.py` | `mock`, `groq` (model fallback), `ollama` |
| `ppedi/ui.py`, `assets/`, `.streamlit/config.toml` | Dark studio-style theme, logo, header, left control panel |
| `ppedi/pipeline.py` | `Session`: ingestion + the 8-step `ask()` |
| `ppedi/evaluation.py` | 19-case suite: hit@k, MRR, answer checks, RBAC blocking, PII leakage, latency |
| `notebooks/` | 00 setup, 01 ingestion, 02 retrieval, 03 privacy, 04 end-to-end, 05 benchmark |
| `data/samples/` | Verizon dummy contract (PDF) + fictional HR, sales and handbook files |

## Layout
The control panel (question, role, scope, settings, upload) sits on the **right** by default. Set `PPEDI_PANEL_SIDE=left` (environment variable, or a line `PPEDI_PANEL_SIDE = "left"` in Streamlit Secrets) to move it back to the left sidebar.

## Roles
| Role | Documents (by category) | Vendor-contract sections | Real values restored in answers | May open on screen (View redacted source) |
|---|---|---|---|---|
| Admin | all | all | person, e-mail, phone, IP, org | everything |
| Compliance_Officer | contracts, hr_records, general, procurement | general + personnel | all types | NRIC, passport, employee ID, DOB |
| HR_Manager | hr_records, general, procurement | general + personnel | person, e-mail, phone | NRIC, passport, employee ID, DOB |
| Finance_Procurement | contracts, sales, general, procurement | general + prices / invoices / terms | person, e-mail, phone, org | bank details, UEN |
| IT_Security | general, procurement | general + technical records | e-mail, IP, org | credential references |
| Sales_Ops | contracts, sales, general, procurement | general only | nothing (placeholders) | nothing |
| Regular_Staff | general, procurement | general only | nothing (placeholders) | nothing |

**Vendor contracts (`procurement` category)** are split into sections before indexing and every chunk carries an access group
(`general`, `procurement`, `hr`, `it_security`), so a role can only retrieve the sections it may read. The purchase-order line on the cover
page is split out as restricted. Questions that clearly ask for restricted data (price, budget, NRIC, router IP ...) are refused up front with the reason.

Edit `ppedi/config.py` to change any of this.

## Design notes and known limits
* **Document filter.** `ask(..., doc_ids=[...])` restricts search to chosen documents; the Streamlit app exposes it. Searching everything is what pulled unrelated contracts into the original answers.
* **Cloud rerankers see sanitized text only.** Reranking happens before redaction in the flow diagram, so for `cohere` the pipeline sanitizes candidates and the query first. Local rerankers use raw text.
* **Vault encryption.** Python's `Fernet` is AES-128-CBC + HMAC, not AES-256. This project uses `AESGCM` with a 256-bit key; use that wording in slides.
* **Hard-redacted content is never restored in answers and never sent to the LLM.** A question about the *rows* of a CDR table gets `[REDACTED_CDR]`; definitions in normal prose are answerable. Roles in `ROLE_VIEW_REDACTED` (default: Admin) can open the raw block **on screen** via *View redacted source*; each view is written to the audit log (role, chunk, type - no content).
* **Detection is not perfect.** Regex + a harvested-name gazetteer + optional Presidio/spaCy-small. Unusual name formats, bare org names (e.g. "Verizon" without Pte. Ltd.) and free-text identifiers can slip through. Treat this as a strong prototype, not a compliance certification.
* **Audit log** stores hashes and counts only: no raw question text, no PII.
* **Groq model IDs** change; confirm `openai/gpt-oss-20b`, `openai/gpt-oss-120b` (and any Qwen ID you add) at console.groq.com/docs/models.
