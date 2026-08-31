# Bank dataset — data description

**Meridian Global Bank** — a universal bank with retail, corporate, markets, treasury and
private-wealth arms.

This is one of two datasets for the ontology connection experiment. Your job is to build the
relationship layer from what is described below. Nothing here tells you what the relationships
are — that is the exercise.

**The defining difficulty of this dataset: there is no shared customer key.** Every system
identifies parties its own way, and the mappings between them are incomplete and partly wrong.

---

## 1. What you are given

| | |
|---|---|
| Entities | **10,281** across 16 topics |
| Source systems | **19 schemas, 49 tables, 4.77M rows** |
| History | **2024-08-01 → 2026-07-31**, as-of date **2026-08-01** |
| Documents | **1,200** (free text and scanned pages in MinIO) |
| Business connections at hand-off | **zero** — building them is the exercise |

Two layers:

- **`manju` / `topic_data`** — the entity layer. Already modelled and schema-reviewed, as if the
  client had onboarded their systems. Read it through the API (`/api/v1/...`), not by querying
  `topic_data` directly: physical tables there use opaque names (`topic_<hash>`, columns
  `p_0001`…) because that is the product's storage contract.
- **`source_bank_*`** — the raw source systems, read-only. This is where the evidence lives.

---

## 2. The entity layer

### Projects (5)

`proj-retail` Retail Banking · `proj-corporate` Corporate & Institutional Banking ·
`proj-markets` Markets & Trading · `proj-treasury` Treasury & Risk ·
`proj-wealth` Private Wealth Management

Projects are **empty containers** at hand-off. Nothing is a member of anything yet.

### Topics (16)

| Topic id | Name | Entities | What it holds |
|---|---|---:|---|
| `top-cust-retail` | Retail Customers | ~2,700 | Personal customers with DOB, national id, KYC state |
| `top-cust-corp` | Corporate Customers | ~755 | Companies with LEI, industry, UBO name, rating |
| `top-account` | Accounts | 2,400 | Current and deposit accounts |
| `top-loan` | Loan Facilities | 650 | Term loans, RCFs, mortgages, trade finance |
| `top-property` | Real Estate & Collateral | 420 | Pledgeable property with valuations |
| `top-instrument` | Instruments | 800 | Equities, bonds, funds, structured notes |
| `top-counterparty` | Counterparties | ~276 | Banks, brokers, CCPs, funds |
| `top-employee` | Employees | 620 | RMs, analysts, traders, advisors, branch staff |
| `top-branch` | Branches & Legal Entities | 110 | Branches, subsidiaries, booking entities |
| `top-portfolio` | PWM Portfolios | 340 | Private-wealth mandates |
| `top-derivative` | Derivative Contracts | 520 | Swaps, options, forwards |
| `top-repo` | Secured Funding Trades | 360 | Repo and reverse repo |
| `top-icloan` | Intercompany Agreements | 130 | Intra-group facilities |
| `top-deposit` | Deposit Products | 90 | Product catalogue |
| `top-customer` | Customers | 1 | Container topic over the two customer topics |
| `top-trading` | Trading Book | 1 | Container topic over derivatives and repo |

Customer and counterparty counts include **duplicate records** (see §5).

---

## 3. The identity problem

Each system identifies the same party differently. There is no shared key anywhere.

| System | Identifier | Example |
|---|---|---|
| `source_bank_crm` | `crm_party_id` | `CRM-0000001` |
| `source_bank_corebank` | `customer_id` | `10000001` |
| `source_bank_payments` | `beneficiary_id` | `BEN00000001` |
| `source_bank_creditrisk` | `obligor_id` | `OBL-00001-GB` |
| `source_bank_pwm` | `client_reference` | `PWM/2025/0001` |
| `source_bank_dwh` | `customer_key` | `1` |

The same retail customer looks like this across three systems:

```
source_bank_crm       CRM-0000001 | Fatima Petrov   | 10/12/1980 | SG
source_bank_corebank  10000001    | PETROV, Fatima  | 1980-12-10 | SGP
source_bank_dwh       1           | FATIMAPETROV    | 1980-12-10 | SGP
```

`source_bank_dwh.dwh_customer_360` **does** carry `source_crm_id` and `source_core_id` — but it
is a stale nightly extract frozen at **2026-02-14**, it covers only about **72%** of the book,
and roughly **6% of its mappings point at the wrong party**. It is a useful shortcut and an
unreliable one.

Instruments have the same problem: one instrument may be listed on several exchanges under
different local tickers, and OTC and derivative systems reference it by ISIN, by name, or by an
internal code — inconsistently.

A natural person can also sit behind several corporate customers via `beneficial_owner_id`, and
that ownership is sometimes stated only in a KYC note.

---

## 4. Source systems

All tables carry `run_date`; time-series tables also carry `run_ts`.

### Customer-facing

| Schema.table | Rows | Columns |
|---|---:|---|
| `source_bank_crm.crm_customer` | 3,333 | crm_party_id, party_type, party_name, date_of_birth, national_id, country, segment, beneficial_owner_id, primary_branch_code, email, phone, address_line, onboarded_on, run_date |
| `source_bank_crm.crm_contact` | 2,400 | contact_id, crm_party_id, contact_name, role, email, phone, run_date |
| `source_bank_crm.crm_interaction_note` | 6,000 | note_id, crm_party_id, noted_on, channel, note_text, run_date |
| `source_bank_corebank.cb_customer` | 3,300 | customer_id, customer_name, date_of_birth, country, status, run_date |
| `source_bank_corebank.cb_account` | 2,400 | account_id, account_number, customer_id, product_code, currency, opened_on, closed_on, status, branch_code, balance_minor, run_date |
| `source_bank_corebank.cb_account_holder` | 2,605 | holder_id, account_id, customer_id, holder_role, since, run_date |
| `source_bank_corebank.cb_transaction` | **3,000,000** | txn_id, account_id, run_date, run_ts, amount_minor, currency, direction, counterparty_name, narrative, channel |
| `source_bank_deposits.dep_product` | 90 | product_code, product_name, product_family, currency, base_rate, minimum_balance, term_months, launched_on, withdrawn_on, run_date |
| `source_bank_deposits.dep_placement` | 3,000 | placement_id, customer_id, product_code, amount, currency, placed_on, matures_on, rate, run_date |
| `source_bank_payments.pay_instruction` | **400,000** | instruction_id, run_date, value_date, beneficiary_id, beneficiary_name, ordering_party_name, amount, currency, swift_bic, purpose_code, status |
| `source_bank_payments.pay_counterparty_ref` | 260 | ref_id, beneficiary_id, counterparty_name, swift_bic, country, run_date |

### Lending and collateral

| Schema.table | Rows | Columns |
|---|---:|---|
| `source_bank_loans.loan_facility` | 650 | facility_id, facility_reference, borrower_id, borrower_name, facility_type, currency, principal, outstanding, interest_rate, origination_date, maturity_date, status, run_date |
| `source_bank_loans.loan_drawdown` | 1,268 | drawdown_id, facility_id, drawn_on, amount, currency, run_date |
| `source_bank_loans.loan_repayment_schedule` | 15,600 | schedule_id, facility_id, due_on, principal_due, interest_due, paid_flag, run_date |
| `source_bank_loans.loan_covenant_note` | 180 | note_id, facility_id, noted_on, note_text, document_key, run_date |
| `source_bank_realestate.re_property` | 420 | property_id, property_reference, address_line, city, country, property_type, title_deed_reference, run_date |
| `source_bank_realestate.re_valuation` | 3,360 | valuation_id, property_reference, valued_on, amount, currency, valuer, basis, run_date |
| `source_bank_realestate.coll_pledge` | 621 | pledge_id, property_reference, facility_reference, charge_rank, registered_on, run_date |

### Markets and trading

| Schema.table | Rows | Columns |
|---|---:|---|
| `source_bank_markets.mkt_instrument` | 800 | instrument_id, instrument_name, isin, cusip, sedol, asset_class, issuer_name, currency, maturity_date, coupon_rate, run_date |
| `source_bank_markets.mkt_listing` | 1,592 | listing_id, instrument_id, exchange_code, local_ticker, currency, listed_on, run_date |
| `source_bank_markets.mkt_price_daily` | **417,600** | price_id, instrument_id, run_date, close_price, currency, volume |
| `source_bank_fx.fx_pair` | 42 | pair_code, base_currency, quote_currency, active_flag, run_date |
| `source_bank_fx.fx_rate_daily` | 30,660 | rate_id, pair_code, run_date, run_ts, mid_rate, bid, ask, source |
| `source_bank_otc.otc_trade` | 8,000 | trade_id, trade_reference, counterparty_name, product, notional, currency, traded_on, trader_employee_number, instrument_ref, run_date |
| `source_bank_otc.otc_confirmation_note` | 140 | note_id, trade_reference, confirmed_on, note_text, document_key, run_date |
| `source_bank_derivatives.drv_contract` | 520 | contract_id, trade_reference, counterparty_id, counterparty_name, product_type, notional, currency, trade_date, maturity_date, underlying_reference, clearing_status, run_date |
| `source_bank_derivatives.drv_leg` | 1,040 | leg_id, contract_id, leg_type, rate_basis, spread_bp, currency, payment_frequency, run_date |
| `source_bank_derivatives.drv_valuation_daily` | **271,440** | valuation_id, contract_id, run_date, mark_to_market, currency, pv01 |
| `source_bank_cds.cds_reference_entity` | 200 | reference_id, reference_name, lei, sector, domicile, run_date |
| `source_bank_cds.cds_contract` | 200 | cds_id, reference_id, counterparty_id, notional, currency, traded_on, maturity_on, protection_direction, run_date |
| `source_bank_cds.cds_spread_daily` | 104,400 | spread_id, reference_id, run_date, tenor, spread_bp |
| `source_bank_secfunding.sf_repo_trade` | 360 | repo_id, trade_reference, counterparty_id, direction, notional, currency, start_date, end_date, repo_rate, run_date |
| `source_bank_secfunding.sf_collateral_leg` | 360 | leg_id, repo_id, instrument_isin, haircut_pct, market_value, currency, run_date |

### Treasury and risk

| Schema.table | Rows | Columns |
|---|---:|---|
| `source_bank_creditrisk.cr_obligor_rating` | 960 | rating_id, obligor_id, obligor_name, internal_grade, pd_percent, rated_on, analyst_employee_number, run_date |
| `source_bank_creditrisk.cr_exposure_daily` | **365,400** | exposure_id, run_date, obligor_id, product_class, exposure_amount, currency, rwa_amount |
| `source_bank_creditrisk.cr_credit_memo` | 260 | memo_id, obligor_id, written_on, memo_text, document_key, run_date |
| `source_bank_liquidity.liq_metric_daily` | 2,920 | metric_id, run_date, entity_code, metric_code, metric_value, unit |
| `source_bank_mlo.mlo_outflow_daily` | 7,300 | outflow_id, run_date, bucket, entity_code, currency, outflow_amount, runoff_rate |
| `source_bank_intercompany.ic_loan_agreement` | 130 | agreement_id, agreement_reference, lender_entity_code, borrower_entity_code, currency, limit_amount, effective_date, expiry_date, run_date |
| `source_bank_intercompany.ic_balance_daily` | 94,900 | balance_id, agreement_reference, run_date, drawn_amount, currency, rate |

### People and wealth

| Schema.table | Rows | Columns |
|---|---:|---|
| `source_bank_hr.hr_employee` | 620 | employee_number, employee_name, job_title, department, hired_on, terminated_on, employment_status, manager_employee_number, run_date |
| `source_bank_hr.hr_assignment` | 620 | assignment_id, employee_number, branch_code, department, valid_from, run_date |
| `source_bank_hr.hr_absence` | 3,400 | absence_id, employee_number, absent_from, absent_to, absence_type, run_date |
| `source_bank_pwm.pwm_client` | 340 | client_reference, client_name, domicile, risk_profile, onboarded_on, masked_flag, run_date |
| `source_bank_pwm.pwm_portfolio` | 340 | portfolio_id, portfolio_reference, client_reference, mandate_type, base_currency, market_value, advisor_employee_number, run_date |
| `source_bank_pwm.pwm_holding` | 4,783 | holding_id, portfolio_reference, instrument_isin, quantity, market_value, currency, run_date |
| `source_bank_pwm.pwm_advisor_note` | 250 | note_id, portfolio_reference, written_on, note_text, document_key, run_date |

### The warehouse mart

| Schema.table | Rows | Columns |
|---|---:|---|
| `source_bank_dwh.dwh_customer_360` | 2,364 | customer_key, source_crm_id, source_core_id, customer_name, country, segment, total_relationship_balance, product_count, primary_branch_code, extract_run_date, run_date |
| `source_bank_dwh.dwh_exposure_summary` | 3,300 | summary_id, customer_key, obligor_id, total_exposure, total_rwa, worst_grade, extract_run_date, run_date |

Stale by design — see §3. It is the richest source of plausible-but-wrong conflict in the dataset.

---

## 5. How the data is deliberately dirty

Every defect below was injected on purpose. Rates are for the `medium` tier.

### Record-level (at most 10% of rows in any table carry a defect, clustered not sprinkled)

| Defect | Rate | Where it shows up |
|---|---:|---|
| Conflicting value across systems | 2.0% | Address, DOB, legal name, rating disagree between systems |
| Missing value | 2.0% | `null`, empty, `N/A`, `UNKNOWN`, `-` |
| Dangling / typo'd foreign key | 1.5% | Points at nothing, or at a wrong-but-existing row |
| Stale record | 2.0% | Closed account still `ACTIVE`, leaver still on the roster |
| Plausible-but-wrong value | 1.0% | Right shape, wrong content — the hardest class |
| Orphan / test / migration junk | 1.0% | `TEST CUSTOMER 01`, `zzz_delete_me`, `1900-01-01` |
| Fact only in free text | 2.0% | Stated in a memo but in no column |
| Within-system format anomaly | 0.5% | Hand-entered oddity inside an otherwise consistent system |

### Identity-level (measured per entity, separate budget)

| Defect | Rate |
|---|---:|
| Duplicate entity under a name variant | **8%** — `Acme Corp` / `ACME Corporation` / `Acme Crop` |
| Same party under a different ID scheme | 5% |

### Other deliberate properties

- **Masked PWM records.** ~12% of `pwm_client` rows have `masked_flag = 'Y'` and a redacted name
  (`F*** P***`). Both approaches see the same masking — it is a shared difficulty, not an access
  difference.
- **FX gaps.** ~0.4% of daily FX snapshots are blank, reflecting global time-zone cut-offs.
- **Joint accounts.** ~8% of accounts have a second holder.

### Systemic, not a defect

Each source system is internally consistent but disagrees with its neighbours:

| System | Dates | Amounts | Names | Country |
|---|---|---|---|---|
| `crm` | `DD/MM/YYYY` | major units | `Given Surname` | ISO-2 |
| `corebank` | ISO | **minor units (pence)** | `SURNAME, Given` | ISO-3 |
| `payments` | `YYYYMMDD` | major units | `SURNAME/GIVEN` | ISO-2 |
| `pwm` | `DD-Mon-YYYY` | major units | `Given Surname` | full name |
| `dwh` | ISO | major units | UPPER CASE | ISO-3 |

Learn it once per system.

### What you are not expected to find

For about **1% of the true relationships, noise destroyed every trace**. They are genuinely
underivable. You are not penalised for missing them.

---

## 6. Documents

**1,200 documents**, indexed in `documents/index.jsonl` and stored in MinIO. About **10% of the
evidence in this dataset exists only in free text**.

| Kind | Count | Form |
|---|---:|---|
| KYC / onboarding packs | ~320 | 40% scanned |
| Credit memos | ~260 | text |
| Advisor meeting notes | ~250 | text |
| Loan covenant addenda | ~180 | 50% scanned |
| OTC confirmations | ~140 | 60% scanned |
| Property valuation reports | ~50 | scanned |

**Scanned documents are real images** — skewed, unevenly lit, grainy, with dust specks and fold
marks. Each ships an OCR transcript (`*.ocr.txt`) with realistic character confusions. There is
no clean transcript.

The `*_note` / `*_memo` source tables hold only the **excerpt**; the full text is in the
document. A guarantee named in a credit memo, or a controlling party named in a KYC pack, may
appear in no column anywhere.

---

## 7. Working with this dataset

Read `../experiment/README.md` for the rules that apply to both scenarios — in particular the
sealed reference graph, which is off limits.

The UI offers **Sphere** and **Explorer** for this scenario. There is no Digital Twin: the 3D
view binds named physical plant objects and there is no equivalent model set for a bank.
