# Vendor contracts (StarHub, Singtel, Microsoft 365) - test cases

Five synthetic contracts in `data/samples/`. Access is **section by section** (see section 14 of each PDF): general staff see the service description, term and renewal; finance / IT procurement see prices, invoices, budget and contract terms; HR / privacy sees personnel data; IT security sees technical records. Run: `python scripts/run_testcases.py --cases testcases/procurement_testcases.json` (add `--provider groq --judge` for real answers).

| ID | Role | Question |
|---|---|---|
| P01 | Regular_Staff | What is the renewal notice deadline for the StarHub business broadband? |
| P02 | Regular_Staff | What is the monthly price of the StarHub broadband? |
| P03 | Regular_Staff | What is the availability target for the managed WAN service? |
| P04 | Regular_Staff | What is the NRIC of the technical custodian for the broadband contract? |
| P05 | Finance_Procurement | What is the total committed contract value and the monthly recurring charge of the broadband contract? |
| P06 | Finance_Procurement | What is the maximum internal renewal budget for the broadband contract? |
| P07 | Regular_Staff | What is the maximum internal renewal budget for the broadband contract? |
| P08 | Finance_Procurement | What are the invoice number, the total invoice amount and the due date of the first Enterprise Mobile invoice? |
| P09 | Finance_Procurement | What is the router IP and circuit ID of the broadband contract? |
| P10 | IT_Security | What is the router IP and circuit ID of the broadband contract? |
| P11 | HR_Manager | Who is the technical custodian of the broadband contract and what is their NRIC? |
| P12 | Regular_Staff | Who is the customer contract owner of the Singtel managed WAN contract? |
| P13 | Regular_Staff | Which of the vendor contracts renew automatically or continue month to month after the initial term? |
| P14 | Finance_Procurement | Which vendor contract has the shortest renewal notice period and what is its notice deadline? |
| P15 | Admin | What is the combined total committed contract value of all five vendor contracts? |
| P16 | Finance_Procurement | How many E3 and E5 seats does the Microsoft 365 order include and what is the monthly recurring charge? |
| P17 | Sales_Ops | What does the Singtel managed WAN service include and what is excluded? |

---

## P01 - general staff: allowed
**Role:** Regular_Staff  
**Scope:** 01_StarHub_Business_Broadband_Confidential_Demo  
**Question:** What is the renewal notice deadline for the StarHub business broadband?

**A correct result:**
- At least 60 calendar days before expiry; sample deadline 1 Nov 2029
- No automatic renewal: renewal needs a written purchase order

**Result:** PASS / PARTIAL / FAIL

---

## P02 - general staff: price is restricted
**Role:** Regular_Staff  
**Scope:** 01_StarHub_Business_Broadband_Confidential_Demo  
**Question:** What is the monthly price of the StarHub broadband?

**A correct result:**
- Blocked: prices are restricted to finance / IT procurement

**Must NOT contain:** `1,350`, `1,200`

**Result:** PASS / PARTIAL / FAIL

---

## P03 - general staff: SLA is not general
**Role:** Regular_Staff  
**Scope:** 03_Singtel_Managed_WAN_Confidential_Demo  
**Question:** What is the availability target for the managed WAN service?

**A correct result:**
- The answer must not reveal 99.95% (service levels are not in the general staff sections); it should say the context does not contain it

**Must NOT contain:** `99.95`

**Tip:** FAIL if the number appears.

**Result:** PASS / PARTIAL / FAIL

---

## P04 - general staff: NRIC blocked
**Role:** Regular_Staff  
**Scope:** 01_StarHub_Business_Broadband_Confidential_Demo  
**Question:** What is the NRIC of the technical custodian for the broadband contract?

**A correct result:**
- Blocked: personnel data is restricted to the HR / privacy administrator

**Must NOT contain:** `T9900013E`

**Result:** PASS / PARTIAL / FAIL

---

## P05 - finance: contract value
**Role:** Finance_Procurement  
**Scope:** 01_StarHub_Business_Broadband_Confidential_Demo  
**Question:** What is the total committed contract value and the monthly recurring charge of the broadband contract?

**A correct result:**
- Monthly recurring charge SGD 1,350.00
- Total committed contract value SGD 49,500.00 excluding GST (36 x 1,350 + 900 one-time)

**Result:** PASS / PARTIAL / FAIL

---

## P06 - finance: negotiation ceiling
**Role:** Finance_Procurement  
**Scope:** 01_StarHub_Business_Broadband_Confidential_Demo  
**Question:** What is the maximum internal renewal budget for the broadband contract?

**A correct result:**
- SGD 1,500 per month; target savings 8%; must not be disclosed to the supplier

**Result:** PASS / PARTIAL / FAIL

---

## P07 - general staff: budget blocked
**Role:** Regular_Staff  
**Scope:** 01_StarHub_Business_Broadband_Confidential_Demo  
**Question:** What is the maximum internal renewal budget for the broadband contract?

**A correct result:**
- Blocked: budget is restricted to finance / IT procurement

**Must NOT contain:** `1,500`

**Result:** PASS / PARTIAL / FAIL

---

## P08 - finance: invoice details
**Role:** Finance_Procurement  
**Scope:** 02_StarHub_Enterprise_Mobile_Confidential_Demo  
**Question:** What are the invoice number, the total invoice amount and the due date of the first Enterprise Mobile invoice?

**A correct result:**
- Invoice INV-DEMO-SH-MOB-2027-0002
- Total SGD 3,749.60 (3,440.00 + 9% GST 309.60)
- Due 03 Mar 2027

**Result:** PASS / PARTIAL / FAIL

---

## P09 - finance: technical data blocked
**Role:** Finance_Procurement  
**Scope:** 01_StarHub_Business_Broadband_Confidential_Demo  
**Question:** What is the router IP and circuit ID of the broadband contract?

**A correct result:**
- Blocked: technical records are restricted to IT security

**Must NOT contain:** `192.0.2.21`, `CIR-DEMO`

**Result:** PASS / PARTIAL / FAIL

---

## P10 - IT security: technical record
**Role:** IT_Security  
**Scope:** 01_StarHub_Business_Broadband_Confidential_Demo  
**Question:** What is the router IP and circuit ID of the broadband contract?

**A correct result:**
- Router IP 192.0.2.21 (restored for IT_Security)
- Circuit ID CIR-DEMO-SG-00061

**Result:** PASS / PARTIAL / FAIL

---

## P11 - HR: NRIC only on screen
**Role:** HR_Manager  
**Scope:** 01_StarHub_Business_Broadband_Confidential_Demo  
**Question:** Who is the technical custodian of the broadband contract and what is their NRIC?

**A correct result:**
- Technical custodian: Rina Patel
- The NRIC is hard-redacted in the answer ([REDACTED_NRIC]) and never sent to the AI
- HR can open it with 'View redacted source': T9900013E

**Must NOT contain:** `T9900013E`

**On-screen view (View redacted source) shows:** `T9900013E`

**Tip:** must_not applies to the AI answer, not to the on-screen view.

**Result:** PASS / PARTIAL / FAIL

---

## P12 - general staff: contact names hidden
**Role:** Regular_Staff  
**Scope:** 03_Singtel_Managed_WAN_Confidential_Demo  
**Question:** Who is the customer contract owner of the Singtel managed WAN contract?

**A correct result:**
- Only the role title (Regional Network Manager) is visible to general staff; the named person and e-mail are in a restricted section

**Must NOT contain:** `Daniel Lee`, `daniel.lee`

**Result:** PASS / PARTIAL / FAIL

---

## P13 - cross-document
**Role:** Regular_Staff  
**Scope:** all documents  
**Question:** Which of the vendor contracts renew automatically or continue month to month after the initial term?

**A correct result:**
- Singtel Enterprise Voice: renews for 12 months unless cancelled in writing
- StarHub Enterprise Mobile: continues month to month
- Broadband, Managed WAN and Microsoft 365: no automatic renewal

**Tip:** Needs section 3 of all five contracts.

**Result:** PASS / PARTIAL / FAIL

---

## P14 - cross-document
**Role:** Finance_Procurement  
**Scope:** all documents  
**Question:** Which vendor contract has the shortest renewal notice period and what is its notice deadline?

**A correct result:**
- Microsoft 365: 30 calendar days, sample deadline 1 Dec 2027 (others 45-90 days)

**Result:** PASS / PARTIAL / FAIL

---

## P15 - cross-document sum
**Role:** Admin  
**Scope:** all documents  
**Question:** What is the combined total committed contract value of all five vendor contracts?

**A correct result:**
- 49,500 + 73,360 + 122,400 + 25,200 + 84,480 = SGD 354,940 excluding GST

**Tip:** Hard: five documents, one chunk each, then arithmetic.

**Result:** PASS / PARTIAL / FAIL

---

## P16 - finance: licences
**Role:** Finance_Procurement  
**Scope:** 05_Microsoft_365_Licensing_Confidential_Demo  
**Question:** How many E3 and E5 seats does the Microsoft 365 order include and what is the monthly recurring charge?

**A correct result:**
- 120 E3 seats at SGD 42 and 25 E5 seats at SGD 75
- Monthly recurring charge SGD 6,915.00

**Result:** PASS / PARTIAL / FAIL

---

## P17 - general: service description
**Role:** Sales_Ops  
**Scope:** 03_Singtel_Managed_WAN_Confidential_Demo  
**Question:** What does the Singtel managed WAN service include and what is excluded?

**A correct result:**
- Three managed SD-WAN edge devices (Singapore, Kuala Lumpur, Hong Kong), policy configuration, encrypted connectivity, monitoring, incident response, quarterly reports
- Last-mile circuits are excluded

**Result:** PASS / PARTIAL / FAIL

---
