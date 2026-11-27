# 04 — Backlog and Traceability

Status: `TODO | IN_PROGRESS | DONE | BLOCKED`. Priority: all Must except ADM-06 (Should). Tests: E2E / NEG ids from `08_Acceptance`. Effort: S/M/L (relative).

| Story | Title | Milestone | Rules | Tests | Effort | Status |
|---|---|---|---|---|---|---|
| ADM-01 | Login and session management | M1 | NFR-02, NFR-01 | NEG-21/22 | M | TODO |
| ADM-02 | Accounts and role assignment | M1 | §2 roles, NFR-01 | NEG-21/22 | M | TODO |
| ADM-04 | Audit viewer | M1 (core) / M9 (UI polish) | BR-17, NFR-08 | NEG-24 | M | TODO |
| ADM-03 | Shared catalogs | M2 | BR-16, BR-10 | NEG-14 | S | TODO |
| SAL-01 | Customer records | M2 | BR-01, BR-16, §5 validation | NEG-03 | M | TODO |
| SAL-02 | Intake and clarification | M2 | BR-01, BR-02, §4.1 | NEG-02 | M | TODO |
| SAL-03 | Assignment and communication log | M2 | BR-17, BR-18 | NEG-24 | S | TODO |
| PUB-05 | CMS | M3 | NFR-12 | NEG-23 | M | TODO |
| PUB-01 | Public company/service pages | M3 | NFR-06, BR-18 | NEG-23 | M | TODO |
| PUB-02 | Submit service request | M3 | BR-01, BR-02, NFR-05, NFR-12 | NEG-01 | M | TODO |
| PUB-03 | Receipt code and token | M3 | BR-01, NFR-03 | NEG-01/02 | S | TODO |
| SAL-04 | Draft/issue quote (+PDF) | M4 | BR-01, BR-03, BR-04 | NEG-04 | L | TODO |
| SAL-05 | Quote versions and responses | M4 | BR-04, NFR-07 | NEG-04 | M | TODO |
| SAL-06 | Accept quote → order | M4 | BR-01, BR-05, NFR-05 | NEG-05 | L | TODO |
| PUB-04 | Public tracking | M4 | BR-01, BR-18, NFR-03 | NEG-02 | M | TODO |
| SAL-07 | Order tracking/update | M5 | BR-13, §5 conflict | NEG-24 | M | TODO |
| SAL-08 | Surcharges | M5 | BR-13 | NEG-15/16 | M | TODO |
| SAL-09 | Cancel before execution | M5 (hooks to M6-M8) | BR-15 | NEG-19 | M | TODO |
| PAY-01 | Receivable computation | M5 | BR-13 | worked example, NEG-16 | M | TODO |
| PAY-02 | Record payment | M5 | BR-13/14, NFR-05 | NEG-17 | L | TODO |
| PAY-03 | Reverse payment | M5 | BR-14 | NEG-18 | M | TODO |
| PAY-04 | Debt lookup | M5 | BR-13 | NEG-18/20 | M | TODO |
| TRN-01 | Fleet and drivers | M6 | BR-08, BR-16 | NEG-07/08 | M | TODO |
| TRN-02 | Dispatch/reassign | M6 | BR-01, BR-07/08 | NEG-06/07/08 | L | TODO |
| TRN-03 | Pickup and transit | M6 | BR-09 | NEG-06/09 | M | TODO |
| TRN-04 | Delivery and completion | M6 | BR-06, NFR-07 | NEG-09 | M | TODO |
| TRN-05 | Incidents and delays | M6 | BR-09 | NEG-09/10 | M | TODO |
| RNT-01 | Search and hold vehicle | M7 | BR-07/08 | NEG-06/07 | M | TODO |
| RNT-02 | Change/release hold | M7 | BR-08 | NEG-08 | M | TODO |
| RNT-03 | Handover report | M7 | BR-09, NFR-07 | NEG-06/11 | M | TODO |
| RNT-04 | Return | M7 | BR-09 | NEG-10/11 | M | TODO |
| RNT-05 | Complete rental | M7 | BR-06 | E2E-02, NEG-11 | S | TODO |
| WHS-01 | Create lot | M8 | BR-01, BR-10 | NEG-14 | M | TODO |
| WHS-02 | Inbound documents | M8 | BR-01, BR-11, NFR-05 | NEG-12 | L | TODO |
| WHS-03 | Partial outbound | M8 | BR-01, BR-11, NFR-05 | NEG-12 | L | TODO |
| WHS-04 | Stock lookup and transport link | M8 | BR-10 | NEG-14 | M | TODO |
| WHS-05 | Adjustments | M8 | BR-01, BR-12 | NEG-13 | L | TODO |
| WHS-06 | Close warehouse service | M8 | BR-11 | NEG-15 | S | TODO |
| ADM-05 | Dashboard | M9 | BR-06, BR-10, BR-13 | NEG-14/20 | M | TODO |
| ADM-06 | CSV export (Should) | M9 | NFR-01 | formula-safety test | S | TODO |

Cross-cutting NFR work packages (tracked in M0 and M10): NFR-01 permission matrix tests · NFR-02/03 security · NFR-04 perf · NFR-06 responsive · NFR-07 uploads · NFR-08 logging · NFR-09 backup/restore · NFR-10/11 deploy/runbook · NFR-12 XSS/rate-limit.

Scenario coverage: E2E-01 (M6 complete + M5 payments) · E2E-02 (M7) · E2E-03 (M8 + M6).
