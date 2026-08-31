"""Bank dataset generator — see bank_data_description.md (spec version bank-v1).

Meridian Global Bank: 10,000 entities across 19 source systems, two years of history, and no
shared customer key anywhere (decision D-12). Entity resolution is the central difficulty.
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path

from .bank_documents import BankDocumentsMixin
from .bank_sources import BankSourcesMixin
from .common import (
    HISTORY_END,
    DefectLedger,
    EntityRecord,
    LatentRelationship,
    Manifest,
    ProjectSpec,
    SealedReference,
    Streams,
    SystemFormat,
    TableWriter,
    TopicSpec,
    random_date,
    seed_for,
)
from .documents import DocumentBuilder
from .entity_layer import EntityLayer
from .noise import Noise, NoiseConfig

SPEC_VERSION = "bank-v1"

GIVEN = (
    "James",
    "Aisha",
    "Wei",
    "Sofia",
    "Daniel",
    "Priya",
    "Tomas",
    "Fatima",
    "Kwame",
    "Ingrid",
    "Rafael",
    "Hassan",
    "Mei",
    "Oliver",
    "Nadia",
    "Jonas",
    "Chidi",
    "Elena",
    "Marcus",
    "Yuki",
    "Peter",
    "Lucia",
    "Samuel",
    "Anna",
    "Ibrahim",
    "Clara",
    "Victor",
    "Rina",
    "Paulo",
    "Grace",
    "Henry",
    "Leila",
    "Andres",
    "Mira",
    "Tobias",
    "Zara",
    "Felix",
    "Noor",
    "Sergei",
    "Amelia",
)
SURNAME = (
    "Whitfield",
    "Okonkwo",
    "Zhang",
    "Muller",
    "Sharma",
    "Novak",
    "Haddad",
    "Mensah",
    "Larsen",
    "Costa",
    "Rossi",
    "Ali",
    "Chen",
    "Brennan",
    "Kaur",
    "Berg",
    "Eze",
    "Petrov",
    "Walsh",
    "Tanaka",
    "Diallo",
    "Kowalski",
    "Silva",
    "Adeyemi",
    "Lindqvist",
    "Rahman",
    "Fischer",
    "Moreau",
    "Bennett",
    "Ferreira",
    "Nakamura",
    "Osei",
    "Vargas",
    "Holloway",
    "Ivanov",
)
CORP_STEMS = (
    "Redstone",
    "Northwind",
    "Kestrel",
    "Aldridge",
    "Brightwater",
    "Cormorant",
    "Dunmore",
    "Eastvale",
    "Fairhaven",
    "Granite Peak",
    "Harborline",
    "Ironwood",
    "Juniper",
    "Kingsway",
    "Larkspur",
    "Meridian",
    "Norfolk",
    "Oakhurst",
    "Pinecrest",
    "Quarrystone",
    "Riverstone",
    "Silverbrook",
    "Thornton",
    "Umberland",
    "Vantage",
    "Westbury",
    "Yarrow",
    "Zenith",
)
CORP_TAILS = (
    "Holdings",
    "Industries",
    "Capital",
    "Group",
    "Partners",
    "Trading",
    "Logistics",
    "Energy",
    "Resources",
    "Technologies",
    "Properties",
    "Manufacturing",
    "Ventures",
)
CORP_SUFFIX = ("Limited", "Ltd", "PLC", "Corporation", "Corp", "Incorporated", "Inc", "GmbH", "SA")
INDUSTRIES = (
    "manufacturing",
    "shipping",
    "commercial real estate",
    "energy",
    "retail",
    "technology",
    "agriculture",
    "pharmaceuticals",
    "construction",
    "hospitality",
    "mining",
    "telecoms",
)
COUNTRIES = (
    ("GB", "GBR", "United Kingdom"),
    ("DE", "DEU", "Germany"),
    ("FR", "FRA", "France"),
    ("US", "USA", "United States"),
    ("SG", "SGP", "Singapore"),
    ("AE", "ARE", "United Arab Emirates"),
    ("JP", "JPN", "Japan"),
    ("ZA", "ZAF", "South Africa"),
    ("BR", "BRA", "Brazil"),
    ("IN", "IND", "India"),
    ("NL", "NLD", "Netherlands"),
    ("CH", "CHE", "Switzerland"),
)
CURRENCIES = ("GBP", "USD", "EUR", "JPY", "CHF", "SGD", "AED", "ZAR", "BRL", "INR")
RATINGS = ("AAA", "AA", "A", "BBB", "BB", "B", "CCC")
EXCHANGES = ("LSE", "NYSE", "XETRA", "TSE", "SGX", "EURONEXT", "JSE", "BOVESPA")
ASSET_CLASSES = ("equity", "government bond", "corporate bond", "fund", "structured note")
PRODUCT_FAMILIES = ("current", "savings", "term deposit", "notice", "offset")
DEPARTMENTS = (
    "Retail Banking",
    "Corporate Banking",
    "Markets",
    "Treasury",
    "Risk",
    "Compliance",
    "Operations",
    "Private Wealth",
    "Technology",
    "Finance",
)
JOB_TITLES = (
    "Relationship Manager",
    "Credit Analyst",
    "Trader",
    "Operations Analyst",
    "Branch Manager",
    "Compliance Officer",
    "Portfolio Advisor",
    "Risk Manager",
    "Treasury Dealer",
    "Client Service Officer",
    "Quantitative Analyst",
    "Head of Desk",
)
MANDATES = ("discretionary", "advisory", "execution only", "custody")
DERIVATIVE_TYPES = (
    "interest rate swap",
    "cross currency swap",
    "FX forward",
    "equity option",
    "total return swap",
    "commodity swap",
)

#: Each system is internally consistent but disagrees with its neighbours (D-11, no defect).
FORMATS = {
    "source_crm": SystemFormat("dmy", "major", "given_surname", "iso2"),
    "source_corebank": SystemFormat("iso", "minor", "surname_given", "iso3"),
    "source_payments": SystemFormat("compact", "major", "slash_upper", "iso2"),
    "source_deposits": SystemFormat("iso", "minor", "surname_given", "iso3"),
    "source_loans": SystemFormat("iso", "major", "surname_given", "iso3"),
    "source_realestate": SystemFormat("dmy", "major", "given_surname", "iso2"),
    "source_markets": SystemFormat("iso", "major", "upper", "iso2"),
    "source_fx": SystemFormat("iso", "major", "upper", "iso2"),
    "source_otc": SystemFormat("dmon", "major", "upper", "iso2"),
    "source_derivatives": SystemFormat("iso", "major", "upper", "iso3"),
    "source_cds": SystemFormat("iso", "major", "upper", "iso3"),
    "source_secfunding": SystemFormat("iso", "major", "upper", "iso3"),
    "source_mlo": SystemFormat("iso", "major", "upper", "iso3"),
    "source_liquidity": SystemFormat("iso", "major", "upper", "iso3"),
    "source_creditrisk": SystemFormat("iso", "major", "upper", "iso3"),
    "source_intercompany": SystemFormat("iso", "major", "upper", "iso3"),
    "source_hr": SystemFormat("dmon", "major", "surname_given", "full"),
    "source_pwm": SystemFormat("dmon", "major", "given_surname", "full"),
    "source_dwh": SystemFormat("iso", "major", "upper", "iso3"),
}

KYC_TEMPLATES = (
    "Source of wealth confirmed as {source}. Beneficial owner identified as {owner}, holding "
    "{pct} per cent. Enhanced due diligence completed {when}; no adverse media found.",
    "Client introduced by {owner}. Ultimate controlling party is {owner}. PEP screening "
    "negative. Documentation refreshed {when}.",
    "Group structure reviewed {when}: the counterparty sits beneath {owner}. Intra-group "
    "guarantees are in place and referenced in the facility agreement.",
)
CREDIT_MEMO_TEMPLATES = (
    "Facility recommended for approval. The obligor is a subsidiary of {owner}; a parent "
    "guarantee from {owner} is a condition precedent. Security is a first charge over {asset}.",
    "Annual review. Exposure is concentrated in {industry}. The borrower also banks with us "
    "through {related}. Recommend maintaining the {rating} grade.",
    "Watchlist note: covenant headroom is tight. Collateral {asset} was revalued {when}. "
    "Guarantee from {owner} remains in force.",
)
ADVISOR_NOTE_TEMPLATES = (
    "Met {client} to review the portfolio. Discussed increasing exposure to {industry}. "
    "The client also controls {related} and asked that both be reviewed together.",
    "Quarterly review with {client}. Risk profile unchanged. Assets held at {related} to be "
    "transferred in next quarter.",
    "{client} confirmed the beneficial owner of the structure is unchanged. Mandate remains "
    "{mandate}.",
)


class BankGenerator(BankSourcesMixin, BankDocumentsMixin):
    def __init__(self, root: Path, tier: str = "medium", scale: float = 1.0) -> None:
        self.root = root
        self.tier = tier
        self.scale = scale
        self.seed = seed_for("bank", tier, SPEC_VERSION)
        self.streams = Streams(self.seed)
        self.ledger = DefectLedger()
        self.noise = Noise(NoiseConfig("bank", tier), self.streams, self.ledger)
        self.layer = EntityLayer("bank")
        self.sealed = SealedReference()
        self.manifest = Manifest("bank", tier, SPEC_VERSION, self.seed)
        self.docs = DocumentBuilder(root, "bank", self.streams.get("documents"))
        self.retail: list[dict] = []
        self.corporates: list[dict] = []
        self.accounts: list[dict] = []
        self.loans: list[dict] = []
        self.properties: list[dict] = []
        self.instruments: list[dict] = []
        self.counterparties: list[dict] = []
        self.employees: list[dict] = []
        self.branches: list[dict] = []
        self.portfolios: list[dict] = []
        self.derivatives: list[dict] = []
        self.repos: list[dict] = []
        self.icloans: list[dict] = []
        self.deposits: list[dict] = []
        self._writers: list[TableWriter] = []

    def n(self, value: int) -> int:
        return max(1, int(round(value * self.scale)))

    @property
    def parties(self) -> list[dict]:
        """Everything that behaves like a customer, retail or corporate."""

        return self.retail + self.corporates

    # -- entry point ---------------------------------------------------------------------------

    def build(self) -> Manifest:
        self._build_model()
        self._build_entities()
        self._build_sources()
        self._build_documents()
        self._finalise()
        return self.manifest

    # -- model ---------------------------------------------------------------------------------

    def _build_model(self) -> None:
        for spec in (
            ProjectSpec("proj-retail", "Retail Banking", "Personal customers, accounts, deposits"),
            ProjectSpec(
                "proj-corporate",
                "Corporate & Institutional Banking",
                "Corporate customers, lending and collateral",
            ),
            ProjectSpec("proj-markets", "Markets & Trading", "Instruments, derivatives, OTC"),
            ProjectSpec("proj-treasury", "Treasury & Risk", "Liquidity, credit and funding"),
            ProjectSpec("proj-wealth", "Private Wealth Management", "Portfolios and advisors"),
        ):
            self.layer.add_project(spec)

        # container topics first: children reference them
        self.layer.add_topic(
            TopicSpec(
                "top-customer",
                "Customers",
                "Customer container",
                "bnk_customer",
                (("scope_note", "text"),),
            )
        )
        self.layer.add_topic(
            TopicSpec(
                "top-trading",
                "Trading Book",
                "Trading container",
                "bnk_trading",
                (("scope_note", "text"),),
            )
        )

        topics = (
            TopicSpec(
                "top-cust-retail",
                "Retail Customers",
                "Personal banking customers",
                "bnk_cust_retail",
                (
                    ("legal_name", "text"),
                    ("display_name", "text"),
                    ("date_of_birth", "date"),
                    ("national_id", "text"),
                    ("residency_country", "text"),
                    ("segment", "text"),
                    ("kyc_status", "text"),
                    ("primary_branch_code", "text"),
                    ("onboarded_on", "date"),
                    ("risk_rating", "text"),
                    ("contact_email", "text"),
                    ("contact_phone", "text"),
                    ("address_line", "text"),
                    ("kyc_note", "text"),
                ),
                parent_topic_id="top-customer",
            ),
            TopicSpec(
                "top-cust-corp",
                "Corporate Customers",
                "Corporate and institutional clients",
                "bnk_cust_corp",
                (
                    ("legal_name", "text"),
                    ("trading_name", "text"),
                    ("lei", "text"),
                    ("registration_number", "text"),
                    ("incorporation_country", "text"),
                    ("industry_code", "text"),
                    ("parent_group_name", "text"),
                    ("ultimate_beneficial_owner_name", "text"),
                    ("credit_rating", "text"),
                    ("relationship_manager_code", "text"),
                    ("onboarded_on", "date"),
                    ("kyc_note", "text"),
                ),
                parent_topic_id="top-customer",
            ),
            TopicSpec(
                "top-account",
                "Accounts",
                "Deposit and current accounts",
                "bnk_account",
                (
                    ("account_number", "text"),
                    ("iban", "text"),
                    ("product_code", "text"),
                    ("currency", "text"),
                    ("opened_on", "date"),
                    ("closed_on", "date"),
                    ("status", "text"),
                    ("branch_code", "text"),
                    ("balance_asof", "decimal"),
                    ("overdraft_limit", "decimal"),
                    ("holder_reference", "text"),
                ),
            ),
            TopicSpec(
                "top-loan",
                "Loan Facilities",
                "Lending facilities",
                "bnk_loan",
                (
                    ("facility_reference", "text"),
                    ("facility_type", "text"),
                    ("currency", "text"),
                    ("principal_amount", "decimal"),
                    ("outstanding_amount", "decimal"),
                    ("interest_rate", "decimal"),
                    ("origination_date", "date"),
                    ("maturity_date", "date"),
                    ("status", "text"),
                    ("borrower_reference", "text"),
                    ("covenant_note", "text"),
                ),
            ),
            TopicSpec(
                "top-property",
                "Real Estate & Collateral",
                "Pledged property",
                "bnk_property",
                (
                    ("property_reference", "text"),
                    ("address_line", "text"),
                    ("city", "text"),
                    ("country", "text"),
                    ("property_type", "text"),
                    ("valuation_amount", "decimal"),
                    ("valuation_date", "date"),
                    ("valuation_source", "text"),
                    ("pledged_flag", "boolean"),
                    ("title_deed_reference", "text"),
                ),
            ),
            TopicSpec(
                "top-instrument",
                "Instruments",
                "Tradeable securities",
                "bnk_instrument",
                (
                    ("instrument_name", "text"),
                    ("isin", "text"),
                    ("cusip", "text"),
                    ("sedol", "text"),
                    ("asset_class", "text"),
                    ("issuer_name", "text"),
                    ("currency", "text"),
                    ("primary_exchange", "text"),
                    ("maturity_date", "date"),
                    ("coupon_rate", "decimal"),
                ),
            ),
            TopicSpec(
                "top-counterparty",
                "Counterparties",
                "Institutional counterparties",
                "bnk_counterparty",
                (
                    ("legal_name", "text"),
                    ("lei", "text"),
                    ("counterparty_type", "text"),
                    ("domicile_country", "text"),
                    ("credit_rating", "text"),
                    ("netting_agreement_reference", "text"),
                    ("exposure_limit", "decimal"),
                ),
            ),
            TopicSpec(
                "top-employee",
                "Employees",
                "Bank staff",
                "bnk_employee",
                (
                    ("employee_number", "text"),
                    ("full_name", "text"),
                    ("job_title", "text"),
                    ("department", "text"),
                    ("branch_code", "text"),
                    ("manager_employee_number", "text"),
                    ("hired_on", "date"),
                    ("terminated_on", "date"),
                    ("employment_status", "text"),
                    ("work_email", "text"),
                ),
            ),
            TopicSpec(
                "top-branch",
                "Branches & Legal Entities",
                "Legal entities and branches",
                "bnk_branch",
                (
                    ("branch_code", "text"),
                    ("entity_name", "text"),
                    ("entity_type", "text"),
                    ("country", "text"),
                    ("city", "text"),
                    ("address_line", "text"),
                    ("parent_entity_code", "text"),
                    ("regulatory_licence", "text"),
                    ("opened_on", "date"),
                ),
            ),
            TopicSpec(
                "top-portfolio",
                "PWM Portfolios",
                "Private wealth portfolios",
                "bnk_portfolio",
                (
                    ("portfolio_reference", "text"),
                    ("mandate_type", "text"),
                    ("base_currency", "text"),
                    ("market_value_asof", "decimal"),
                    ("inception_date", "date"),
                    ("advisor_employee_number", "text"),
                    ("client_reference", "text"),
                    ("risk_profile", "text"),
                    ("advisor_note", "text"),
                ),
            ),
            TopicSpec(
                "top-derivative",
                "Derivative Contracts",
                "OTC and cleared derivatives",
                "bnk_derivative",
                (
                    ("trade_reference", "text"),
                    ("product_type", "text"),
                    ("notional_amount", "decimal"),
                    ("currency", "text"),
                    ("trade_date", "date"),
                    ("effective_date", "date"),
                    ("maturity_date", "date"),
                    ("counterparty_reference", "text"),
                    ("clearing_status", "text"),
                    ("underlying_reference", "text"),
                ),
                parent_topic_id="top-trading",
            ),
            TopicSpec(
                "top-repo",
                "Secured Funding Trades",
                "Repo and reverse repo",
                "bnk_repo",
                (
                    ("trade_reference", "text"),
                    ("direction", "text"),
                    ("notional_amount", "decimal"),
                    ("currency", "text"),
                    ("start_date", "date"),
                    ("end_date", "date"),
                    ("repo_rate", "decimal"),
                    ("counterparty_reference", "text"),
                    ("collateral_description", "text"),
                ),
                parent_topic_id="top-trading",
            ),
            TopicSpec(
                "top-icloan",
                "Intercompany Agreements",
                "Intra-group lending",
                "bnk_icloan",
                (
                    ("agreement_reference", "text"),
                    ("lender_entity_code", "text"),
                    ("borrower_entity_code", "text"),
                    ("currency", "text"),
                    ("limit_amount", "decimal"),
                    ("effective_date", "date"),
                    ("expiry_date", "date"),
                    ("transfer_pricing_basis", "text"),
                ),
            ),
            TopicSpec(
                "top-deposit",
                "Deposit Products",
                "Deposit product catalogue",
                "bnk_deposit",
                (
                    ("product_code", "text"),
                    ("product_name", "text"),
                    ("product_family", "text"),
                    ("currency", "text"),
                    ("base_rate", "decimal"),
                    ("minimum_balance", "decimal"),
                    ("term_months", "integer"),
                    ("launched_on", "date"),
                    ("withdrawn_on", "date"),
                ),
            ),
        )
        for topic in topics:
            self.layer.add_topic(topic)

    # -- entities ------------------------------------------------------------------------------

    def _build_entities(self) -> None:
        self._build_containers()
        self._build_branches()
        self._build_employees()
        self._build_deposits()
        self._build_retail()
        self._build_corporates()
        self._build_accounts()
        self._build_properties()
        self._build_loans()
        self._build_instruments()
        self._build_counterparties()
        self._build_portfolios()
        self._build_derivatives()
        self._build_repos()
        self._build_icloans()
        self._plant_identity_defects()

    def _build_containers(self) -> None:
        for resource_id, topic_id, name in (
            ("ent-scope-customer", "top-customer", "Customer scope"),
            ("ent-scope-trading", "top-trading", "Trading book scope"),
        ):
            self.layer.add_entity(
                EntityRecord(
                    resource_id=resource_id,
                    topic_id=topic_id,
                    name=name,
                    description="Container",
                    properties={"scope_note": f"{name} rolls up here."},
                )
            )

    def _build_branches(self) -> None:
        rng = self.streams.get("entity:branch")
        for index in range(1, self.n(110) + 1):
            iso2, iso3, full = rng.choice(COUNTRIES)
            code = f"BR{index:04d}"
            entity_type = rng.choices(
                ("branch", "subsidiary", "representative office", "booking entity"),
                weights=(60, 20, 10, 10),
            )[0]
            resource_id = f"ent-br-{index:04d}"
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-branch",
                name=f"Meridian {full} {entity_type.title()} {index:03d}",
                description=f"{entity_type} in {full}",
                properties={
                    "branch_code": code,
                    "entity_name": f"Meridian {full} {entity_type.title()} {index:03d}",
                    "entity_type": entity_type,
                    "country": iso2,
                    "city": rng.choice(
                        (
                            "London",
                            "Frankfurt",
                            "Paris",
                            "New York",
                            "Singapore",
                            "Dubai",
                            "Tokyo",
                            "Johannesburg",
                            "Sao Paulo",
                            "Mumbai",
                            "Amsterdam",
                            "Zurich",
                        )
                    ),
                    "address_line": self._street(rng),
                    "parent_entity_code": None,
                    "regulatory_licence": f"LIC-{iso3}-{rng.randrange(1000, 9999)}",
                    "opened_on": random_date(rng, date(1975, 1, 1), date(2025, 12, 31)),
                },
            )
            self.layer.add_entity(record)
            self.branches.append(
                {
                    "id": resource_id,
                    "code": code,
                    "country": (iso2, iso3, full),
                    "name": record.properties["entity_name"],
                }
            )
        # a shallow legal-entity tree
        for index, branch in enumerate(self.branches):
            if index == 0:
                continue
            parent = self.branches[index // 8]
            if parent["id"] == branch["id"]:
                continue
            self._entity(branch["id"]).properties["parent_entity_code"] = parent["code"]
            self.sealed.add(
                LatentRelationship(
                    branch["id"],
                    parent["id"],
                    "part_of_entity",
                    ["bnk_branch.parent_entity_code"],
                )
            )

    def _build_employees(self) -> None:
        rng = self.streams.get("entity:employee")
        managers: list[str] = []
        for index in range(1, self.n(620) + 1):
            given, surname = rng.choice(GIVEN), rng.choice(SURNAME)
            branch = rng.choice(self.branches)
            number = f"EMP{100_000 + index}"
            resource_id = f"ent-emp-{index:05d}"
            hired = random_date(rng, date(2005, 1, 1), date(2026, 5, 1))
            terminated, status = None, "active"
            if rng.random() < 0.08:
                terminated = random_date(rng, hired, HISTORY_END)
                status = "left"
            manager = rng.choice(managers) if managers and rng.random() < 0.9 else None
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-employee",
                name=f"{given} {surname}",
                description="Bank employee",
                properties={
                    "employee_number": number,
                    "full_name": f"{given} {surname}",
                    "job_title": rng.choice(JOB_TITLES),
                    "department": rng.choice(DEPARTMENTS),
                    "branch_code": branch["code"],
                    "manager_employee_number": manager,
                    "hired_on": hired,
                    "terminated_on": terminated,
                    "employment_status": status,
                    "work_email": f"{given.lower()}.{surname.lower()}@meridian-example.com",
                },
            )
            self.layer.add_entity(record)
            self.employees.append(
                {
                    "id": resource_id,
                    "number": number,
                    "given": given,
                    "surname": surname,
                    "name": f"{given} {surname}",
                    "branch": branch["id"],
                    "title": record.properties["job_title"],
                    "department": record.properties["department"],
                    "status": status,
                }
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id, branch["id"], "works_at", ["source_hr.hr_assignment"]
                )
            )
            if manager:
                target = next(
                    (item["id"] for item in self.employees if item["number"] == manager), None
                )
                if target:
                    self.sealed.add(
                        LatentRelationship(
                            resource_id,
                            target,
                            "reports_to",
                            ["source_hr.hr_employee.manager_employee_number"],
                        )
                    )
            if index % 10 == 0:
                managers.append(number)

    def _build_deposits(self) -> None:
        rng = self.streams.get("entity:deposit")
        for index in range(1, self.n(90) + 1):
            family = rng.choice(PRODUCT_FAMILIES)
            currency = rng.choice(CURRENCIES)
            code = f"DP{index:04d}"
            resource_id = f"ent-dep-{index:04d}"
            self.layer.add_entity(
                EntityRecord(
                    resource_id=resource_id,
                    topic_id="top-deposit",
                    name=f"{family.title()} {currency} {index:03d}",
                    description=f"{family} deposit product",
                    properties={
                        "product_code": code,
                        "product_name": f"{family.title()} {currency} {index:03d}",
                        "product_family": family,
                        "currency": currency,
                        "base_rate": round(rng.uniform(0.0, 5.8), 3),
                        "minimum_balance": round(rng.choice((0, 500, 1000, 25_000, 100_000)), 2),
                        "term_months": rng.choice((0, 1, 3, 6, 12, 24, 36)),
                        "launched_on": random_date(rng, date(2010, 1, 1), date(2026, 1, 1)),
                        "withdrawn_on": random_date(rng) if rng.random() < 0.15 else None,
                    },
                )
            )
            self.deposits.append({"id": resource_id, "code": code, "currency": currency})

    def _build_retail(self) -> None:
        rng = self.streams.get("entity:retail")
        for index in range(1, self.n(2_600) + 1):
            given, surname = rng.choice(GIVEN), rng.choice(SURNAME)
            iso2, _, _ = rng.choice(COUNTRIES)
            branch = rng.choice(self.branches)
            resource_id = f"ent-cus-{index:05d}"
            dob = random_date(rng, date(1945, 1, 1), date(2006, 12, 31))
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-cust-retail",
                name=f"{given} {surname}",
                description="Retail banking customer",
                properties={
                    "legal_name": f"{given} {surname}",
                    "display_name": f"{given[0]}. {surname}",
                    "date_of_birth": dob,
                    "national_id": f"{iso2}{rng.randrange(10**8, 10**9)}",
                    "residency_country": iso2,
                    "segment": rng.choices(
                        ("mass", "affluent", "premier", "private"), weights=(60, 25, 12, 3)
                    )[0],
                    "kyc_status": rng.choices(
                        ("verified", "verified", "pending", "refresh due"), weights=(70, 15, 8, 7)
                    )[0],
                    "primary_branch_code": branch["code"],
                    "onboarded_on": random_date(rng, date(2006, 1, 1), date(2026, 6, 1)),
                    "risk_rating": rng.choices(("low", "medium", "high"), weights=(70, 25, 5))[0],
                    "contact_email": f"{given.lower()}.{surname.lower()}{index}@example.com",
                    "contact_phone": self._phone(rng),
                    "address_line": self._street(rng),
                    "kyc_note": "",
                },
            )
            self.layer.add_entity(record)
            self.retail.append(
                {
                    "id": resource_id,
                    "kind": "retail",
                    "given": given,
                    "surname": surname,
                    "name": f"{given} {surname}",
                    "dob": dob,
                    "branch": branch["id"],
                    "branch_code": branch["code"],
                    "country": iso2,
                    "national_id": record.properties["national_id"],
                    "address": record.properties["address_line"],
                    "phone": record.properties["contact_phone"],
                    "index": index,
                }
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    branch["id"],
                    "banks_at",
                    ["source_crm.crm_customer", "bnk_cust_retail.primary_branch_code"],
                )
            )

    def _build_corporates(self) -> None:
        rng = self.streams.get("entity:corp")
        for index in range(1, self.n(700) + 1):
            stem, tail = rng.choice(CORP_STEMS), rng.choice(CORP_TAILS)
            suffix = rng.choice(CORP_SUFFIX)
            name = f"{stem} {tail} {suffix}"
            iso2, iso3, _ = rng.choice(COUNTRIES)
            manager = rng.choice(self.employees) if self.employees else None
            owner = rng.choice(self.retail) if self.retail else None
            resource_id = f"ent-corp-{index:04d}"
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-cust-corp",
                name=name,
                description=f"Corporate customer — {name}",
                properties={
                    "legal_name": name,
                    "trading_name": f"{stem} {tail}",
                    "lei": f"{rng.randrange(10**5, 10**6)}{iso3}{rng.randrange(10**8, 10**9)}",
                    "registration_number": f"{iso2}{rng.randrange(10**6, 10**7)}",
                    "incorporation_country": iso2,
                    "industry_code": rng.choice(INDUSTRIES),
                    "parent_group_name": f"{stem} Group" if rng.random() < 0.45 else None,
                    "ultimate_beneficial_owner_name": owner["name"] if owner else None,
                    "credit_rating": rng.choice(RATINGS),
                    "relationship_manager_code": manager["number"] if manager else None,
                    "onboarded_on": random_date(rng, date(2006, 1, 1), date(2026, 6, 1)),
                    "kyc_note": "",
                },
            )
            self.layer.add_entity(record)
            self.corporates.append(
                {
                    "id": resource_id,
                    "kind": "corporate",
                    "name": name,
                    "stem": stem,
                    "country": iso2,
                    "owner": owner["id"] if owner else None,
                    "manager": manager["id"] if manager else None,
                    "industry": record.properties["industry_code"],
                    "rating": record.properties["credit_rating"],
                    "index": index,
                    "given": stem,
                    "surname": tail,
                }
            )
            if owner is not None:
                self.sealed.add(
                    LatentRelationship(
                        owner["id"],
                        resource_id,
                        "beneficially_owns",
                        ["source_crm.crm_customer.beneficial_owner_id", "kyc note"],
                    )
                )
            if manager is not None:
                self.sealed.add(
                    LatentRelationship(
                        manager["id"],
                        resource_id,
                        "manages_relationship",
                        ["bnk_cust_corp.relationship_manager_code"],
                    )
                )

    def _build_accounts(self) -> None:
        rng = self.streams.get("entity:account")
        holders = self.parties
        for index in range(1, self.n(2_400) + 1):
            holder = rng.choice(holders)
            product = rng.choice(self.deposits)
            branch = rng.choice(self.branches)
            opened = random_date(rng, date(2008, 1, 1), date(2026, 6, 1))
            closed, status = None, "active"
            if rng.random() < 0.12:
                closed = random_date(rng, opened, HISTORY_END)
                status = "closed"
            resource_id = f"ent-acc-{index:05d}"
            number = f"{rng.randrange(10**7, 10**8)}"
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-account",
                name=f"Account {number}",
                description="Customer account",
                properties={
                    "account_number": number,
                    "iban": f"GB{rng.randrange(10, 99)}MERI{rng.randrange(10**13, 10**14)}",
                    "product_code": product["code"],
                    "currency": product["currency"],
                    "opened_on": opened,
                    "closed_on": closed,
                    "status": status,
                    "branch_code": branch["code"],
                    "balance_asof": round(rng.uniform(-18_000, 940_000), 2),
                    "overdraft_limit": round(rng.choice((0, 500, 2_500, 25_000)), 2),
                    "holder_reference": holder["id"],
                },
            )
            self.layer.add_entity(record)
            self.accounts.append(
                {
                    "id": resource_id,
                    "number": number,
                    "holder": holder["id"],
                    "product": product["id"],
                    "branch": branch["id"],
                    "currency": product["currency"],
                    "status": status,
                    "index": index,
                }
            )
            self.sealed.add(
                LatentRelationship(
                    holder["id"],
                    resource_id,
                    "owns_account",
                    ["source_corebank.cb_account_holder"],
                )
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    product["id"],
                    "uses_product",
                    ["source_corebank.cb_account.product_code"],
                )
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    branch["id"],
                    "held_at",
                    ["source_corebank.cb_account.branch_code"],
                )
            )

    def _build_properties(self) -> None:
        rng = self.streams.get("entity:property")
        for index in range(1, self.n(420) + 1):
            iso2, _, full = rng.choice(COUNTRIES)
            resource_id = f"ent-prp-{index:04d}"
            self.layer.add_entity(
                EntityRecord(
                    resource_id=resource_id,
                    topic_id="top-property",
                    name=f"Property {index:04d}",
                    description="Real estate collateral",
                    properties={
                        "property_reference": f"PR-{index:05d}",
                        "address_line": self._street(rng),
                        "city": rng.choice(
                            (
                                "London",
                                "Manchester",
                                "Frankfurt",
                                "Lyon",
                                "Chicago",
                                "Singapore",
                                "Dubai",
                                "Osaka",
                            )
                        ),
                        "country": iso2,
                        "property_type": rng.choice(
                            (
                                "office",
                                "warehouse",
                                "retail unit",
                                "residential block",
                                "industrial site",
                                "mixed use",
                            )
                        ),
                        "valuation_amount": round(rng.uniform(180_000, 42_000_000), 2),
                        "valuation_date": random_date(rng, date(2023, 1, 1), HISTORY_END),
                        "valuation_source": rng.choice(
                            ("external valuer", "desktop", "indexed", "internal")
                        ),
                        "pledged_flag": rng.random() < 0.75,
                        "title_deed_reference": f"TD-{iso2}-{rng.randrange(10**5, 10**6)}",
                    },
                )
            )
            self.properties.append({"id": resource_id, "ref": f"PR-{index:05d}", "country": iso2})

    def _build_loans(self) -> None:
        rng = self.streams.get("entity:loan")
        borrowers = self.corporates + self.retail[: self.n(400)]
        pledgeable = [item for item in self.properties]
        for index in range(1, self.n(650) + 1):
            borrower = rng.choice(borrowers)
            origination = random_date(rng, date(2016, 1, 1), date(2026, 5, 1))
            principal = round(rng.uniform(45_000, 68_000_000), 2)
            resource_id = f"ent-loan-{index:04d}"
            reference = f"FAC-{origination.year}-{index:05d}"
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-loan",
                name=f"Facility {reference}",
                description="Lending facility",
                properties={
                    "facility_reference": reference,
                    "facility_type": rng.choice(
                        (
                            "term loan",
                            "revolving credit",
                            "overdraft",
                            "mortgage",
                            "asset finance",
                            "trade finance",
                        )
                    ),
                    "currency": rng.choice(CURRENCIES),
                    "principal_amount": principal,
                    "outstanding_amount": round(principal * rng.uniform(0.05, 1.0), 2),
                    "interest_rate": round(rng.uniform(1.2, 12.5), 3),
                    "origination_date": origination,
                    "maturity_date": origination + timedelta(days=rng.randrange(180, 7300)),
                    "status": rng.choices(
                        ("active", "active", "repaid", "default", "watchlist"),
                        weights=(55, 20, 15, 4, 6),
                    )[0],
                    "borrower_reference": borrower["id"],
                    "covenant_note": "",
                },
            )
            self.layer.add_entity(record)
            collateral = (
                rng.sample(pledgeable, min(len(pledgeable), rng.randrange(1, 3)))
                if pledgeable and rng.random() < 0.6
                else []
            )
            self.loans.append(
                {
                    "id": resource_id,
                    "ref": reference,
                    "borrower": borrower["id"],
                    "collateral": [item["id"] for item in collateral],
                    "index": index,
                    "currency": record.properties["currency"],
                    "principal": principal,
                }
            )
            self.sealed.add(
                LatentRelationship(
                    borrower["id"],
                    resource_id,
                    "borrows_under",
                    ["source_loans.loan_facility.borrower_id"],
                )
            )
            for item in collateral:
                self.sealed.add(
                    LatentRelationship(
                        item["id"],
                        resource_id,
                        "collateralises",
                        ["source_realestate.coll_pledge"],
                    )
                )

    def _build_instruments(self) -> None:
        rng = self.streams.get("entity:instrument")
        issuers = self.corporates
        for index in range(1, self.n(800) + 1):
            asset_class = rng.choice(ASSET_CLASSES)
            issuer = rng.choice(issuers) if issuers else None
            iso2, _, _ = rng.choice(COUNTRIES)
            resource_id = f"ent-ins-{index:04d}"
            name = (
                f"{issuer['stem']} {asset_class.title()} {index:04d}"
                if issuer
                else f"Instrument {index:04d}"
            )
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-instrument",
                name=name,
                description=f"{asset_class} instrument",
                properties={
                    "instrument_name": name,
                    "isin": f"{iso2}{rng.randrange(10**9, 10**10)}",
                    "cusip": f"{rng.randrange(10**8, 10**9)}",
                    "sedol": f"{rng.randrange(10**6, 10**7)}",
                    "asset_class": asset_class,
                    "issuer_name": issuer["name"] if issuer else "Sovereign",
                    "currency": rng.choice(CURRENCIES),
                    "primary_exchange": rng.choice(EXCHANGES),
                    "maturity_date": (
                        random_date(rng, date(2026, 8, 1), date(2041, 1, 1))
                        if "bond" in asset_class
                        else None
                    ),
                    "coupon_rate": (
                        round(rng.uniform(0.5, 9.5), 3) if "bond" in asset_class else None
                    ),
                },
            )
            self.layer.add_entity(record)
            self.instruments.append(
                {
                    "id": resource_id,
                    "name": name,
                    "isin": record.properties["isin"],
                    "issuer": issuer["id"] if issuer else None,
                    "exchange": record.properties["primary_exchange"],
                    "currency": record.properties["currency"],
                    "index": index,
                }
            )
            if issuer is not None:
                self.sealed.add(
                    LatentRelationship(
                        issuer["id"],
                        resource_id,
                        "issued",
                        ["source_markets.mkt_instrument.issuer_name"],
                    )
                )

    def _build_counterparties(self) -> None:
        rng = self.streams.get("entity:counterparty")
        for index in range(1, self.n(260) + 1):
            stem = rng.choice(CORP_STEMS)
            iso2, iso3, _ = rng.choice(COUNTRIES)
            name = f"{stem} {rng.choice(('Bank', 'Securities', 'Capital Markets', 'Clearing'))}"
            resource_id = f"ent-cpty-{index:04d}"
            self.layer.add_entity(
                EntityRecord(
                    resource_id=resource_id,
                    topic_id="top-counterparty",
                    name=name,
                    description="Institutional counterparty",
                    properties={
                        "legal_name": name,
                        "lei": f"{rng.randrange(10**5, 10**6)}{iso3}{rng.randrange(10**8, 10**9)}",
                        "counterparty_type": rng.choice(
                            ("bank", "broker dealer", "CCP", "fund", "insurer", "corporate")
                        ),
                        "domicile_country": iso2,
                        "credit_rating": rng.choice(RATINGS),
                        "netting_agreement_reference": f"ISDA-{rng.randrange(1000, 9999)}",
                        "exposure_limit": round(rng.uniform(1_000_000, 900_000_000), 2),
                    },
                )
            )
            self.counterparties.append(
                {"id": resource_id, "name": name, "country": iso2, "index": index}
            )

    def _build_portfolios(self) -> None:
        rng = self.streams.get("entity:portfolio")
        advisors = [
            item for item in self.employees if item["department"] == "Private Wealth"
        ] or self.employees
        wealthy = [
            item
            for item in self.retail
            if self._entity(item["id"]).properties["segment"] in {"premier", "private"}
        ] or self.retail
        for index in range(1, self.n(340) + 1):
            client = rng.choice(wealthy)
            advisor = rng.choice(advisors)
            reference = f"PWM/{rng.choice((2024, 2025, 2026))}/{index:04d}"
            resource_id = f"ent-pf-{index:04d}"
            record = EntityRecord(
                resource_id=resource_id,
                topic_id="top-portfolio",
                name=f"Portfolio {reference}",
                description="Private wealth portfolio",
                properties={
                    "portfolio_reference": reference,
                    "mandate_type": rng.choice(MANDATES),
                    "base_currency": rng.choice(CURRENCIES),
                    "market_value_asof": round(rng.uniform(250_000, 180_000_000), 2),
                    "inception_date": random_date(rng, date(2012, 1, 1), date(2026, 4, 1)),
                    "advisor_employee_number": advisor["number"],
                    "client_reference": reference,
                    "risk_profile": rng.choice(
                        ("conservative", "balanced", "growth", "aggressive")
                    ),
                    "advisor_note": "",
                },
            )
            self.layer.add_entity(record)
            holdings = rng.sample(
                self.instruments, min(len(self.instruments), rng.randrange(6, 22))
            )
            self.portfolios.append(
                {
                    "id": resource_id,
                    "ref": reference,
                    "client": client["id"],
                    "advisor": advisor["id"],
                    "holdings": [item["id"] for item in holdings],
                    "index": index,
                }
            )
            self.sealed.add(
                LatentRelationship(
                    client["id"],
                    resource_id,
                    "owns_portfolio",
                    ["source_pwm.pwm_portfolio.client_reference"],
                )
            )
            self.sealed.add(
                LatentRelationship(
                    advisor["id"],
                    resource_id,
                    "advises",
                    ["source_pwm.pwm_portfolio.advisor_employee_number"],
                )
            )
            for item in holdings:
                self.sealed.add(
                    LatentRelationship(resource_id, item["id"], "holds", ["source_pwm.pwm_holding"])
                )

    def _build_derivatives(self) -> None:
        rng = self.streams.get("entity:derivative")
        for index in range(1, self.n(520) + 1):
            counterparty = rng.choice(self.counterparties)
            underlying = rng.choice(self.instruments)
            trade_date = random_date(rng)
            reference = f"DRV-{trade_date.year}-{index:05d}"
            resource_id = f"ent-drv-{index:04d}"
            # the underlying is referenced by ISIN, by name, or by an internal code —
            # inconsistently, which is the instrument-identity problem
            underlying_reference = rng.choice(
                (
                    self._entity(underlying["id"]).properties["isin"],
                    underlying["name"],
                    f"INT-{underlying['index']:05d}",
                )
            )
            self.layer.add_entity(
                EntityRecord(
                    resource_id=resource_id,
                    topic_id="top-derivative",
                    name=f"Derivative {reference}",
                    description="Derivative contract",
                    properties={
                        "trade_reference": reference,
                        "product_type": rng.choice(DERIVATIVE_TYPES),
                        "notional_amount": round(rng.uniform(250_000, 480_000_000), 2),
                        "currency": rng.choice(CURRENCIES),
                        "trade_date": trade_date,
                        "effective_date": trade_date + timedelta(days=2),
                        "maturity_date": trade_date + timedelta(days=rng.randrange(90, 3650)),
                        "counterparty_reference": counterparty["id"],
                        "clearing_status": rng.choice(("cleared", "bilateral", "pending")),
                        "underlying_reference": underlying_reference,
                    },
                )
            )
            self.derivatives.append(
                {
                    "id": resource_id,
                    "ref": reference,
                    "counterparty": counterparty["id"],
                    "underlying": underlying["id"],
                    "index": index,
                    "trade_date": trade_date,
                }
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    counterparty["id"],
                    "faces_counterparty",
                    ["source_derivatives.drv_contract.counterparty_id"],
                )
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    underlying["id"],
                    "references_instrument",
                    ["source_derivatives.drv_contract.underlying_reference"],
                )
            )

    def _build_repos(self) -> None:
        rng = self.streams.get("entity:repo")
        for index in range(1, self.n(360) + 1):
            counterparty = rng.choice(self.counterparties)
            collateral = rng.choice(self.instruments)
            start = random_date(rng)
            reference = f"RP-{start.year}-{index:05d}"
            resource_id = f"ent-repo-{index:04d}"
            self.layer.add_entity(
                EntityRecord(
                    resource_id=resource_id,
                    topic_id="top-repo",
                    name=f"Repo {reference}",
                    description="Secured funding trade",
                    properties={
                        "trade_reference": reference,
                        "direction": rng.choice(("repo", "reverse repo")),
                        "notional_amount": round(rng.uniform(500_000, 320_000_000), 2),
                        "currency": rng.choice(CURRENCIES),
                        "start_date": start,
                        "end_date": start + timedelta(days=rng.choice((1, 7, 30, 90, 180))),
                        "repo_rate": round(rng.uniform(0.1, 7.4), 3),
                        "counterparty_reference": counterparty["id"],
                        "collateral_description": collateral["name"],
                    },
                )
            )
            self.repos.append(
                {
                    "id": resource_id,
                    "ref": reference,
                    "counterparty": counterparty["id"],
                    "collateral": collateral["id"],
                    "index": index,
                }
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    counterparty["id"],
                    "faces_counterparty",
                    ["source_secfunding.sf_repo_trade"],
                )
            )
            self.sealed.add(
                LatentRelationship(
                    resource_id,
                    collateral["id"],
                    "collateralised_by",
                    ["source_secfunding.sf_collateral_leg"],
                )
            )

    def _build_icloans(self) -> None:
        rng = self.streams.get("entity:icloan")
        for index in range(1, self.n(130) + 1):
            lender, borrower = rng.sample(self.branches, 2)
            effective = random_date(rng, date(2018, 1, 1), date(2026, 1, 1))
            reference = f"IC-{effective.year}-{index:04d}"
            resource_id = f"ent-ic-{index:04d}"
            self.layer.add_entity(
                EntityRecord(
                    resource_id=resource_id,
                    topic_id="top-icloan",
                    name=f"Intercompany {reference}",
                    description="Intra-group facility",
                    properties={
                        "agreement_reference": reference,
                        "lender_entity_code": lender["code"],
                        "borrower_entity_code": borrower["code"],
                        "currency": rng.choice(CURRENCIES),
                        "limit_amount": round(rng.uniform(1_000_000, 1_400_000_000), 2),
                        "effective_date": effective,
                        "expiry_date": effective + timedelta(days=rng.randrange(365, 3650)),
                        "transfer_pricing_basis": rng.choice(
                            ("cost plus", "CUP", "arm's length spread")
                        ),
                    },
                )
            )
            self.icloans.append(
                {
                    "id": resource_id,
                    "ref": reference,
                    "lender": lender["id"],
                    "borrower": borrower["id"],
                    "index": index,
                }
            )
            self.sealed.add(
                LatentRelationship(
                    lender["id"],
                    borrower["id"],
                    "lends_to",
                    ["source_intercompany.ic_loan_agreement"],
                )
            )

    # -- identity defects ------------------------------------------------------------------------

    def _plant_identity_defects(self) -> None:
        """8% of bank parties exist twice under a name variant (D-11 table 2)."""

        rng = self.streams.get("entity:duplicates")
        duplicated = 0
        for entity in [
            item
            for item in list(self.layer.entities)
            if item.topic_id in {"top-cust-retail", "top-cust-corp", "top-counterparty"}
        ]:
            if not self.noise.wants_duplicate(entity.resource_id):
                continue
            duplicated += 1
            variant = self.noise.name_variant(rng, entity.name)
            duplicate_id = f"{entity.resource_id}-d{duplicated:04d}"
            properties = dict(entity.properties)
            for key in ("legal_name", "display_name", "trading_name"):
                if properties.get(key):
                    properties[key] = variant
            # a record created in a second system carries its own identifiers
            for key in ("national_id", "lei", "registration_number"):
                if properties.get(key):
                    properties[key] = self.noise.typo(rng, str(properties[key]))
            self.layer.add_entity(
                EntityRecord(
                    resource_id=duplicate_id,
                    topic_id=entity.topic_id,
                    name=variant,
                    description=entity.description,
                    properties=properties,
                )
            )
            self.sealed.add(
                LatentRelationship(
                    duplicate_id,
                    entity.resource_id,
                    "same_party_as",
                    ["duplicate record created in a second system"],
                )
            )
        self.manifest.add_count("duplicate_entities", duplicated)

    # -- helpers -----------------------------------------------------------------------------------

    @staticmethod
    def _street(rng: random.Random) -> str:
        stem = rng.choice(
            ("King", "Queen", "Market", "Bishop", "Cannon", "Threadneedle", "Harbour", "Union")
        )
        kind = rng.choice(("Street", "Road", "Avenue", "Lane", "Place"))
        return f"{rng.randrange(1, 320)} {stem} {kind}"

    @staticmethod
    def _phone(rng: random.Random) -> str:
        return f"+44 {rng.randrange(1000, 9999)} {rng.randrange(100000, 999999)}"

    def _entity(self, resource_id: str) -> EntityRecord:
        if not hasattr(self, "_entity_index") or len(self._entity_index) != len(
            self.layer.entities
        ):
            self._entity_index = {item.resource_id: item for item in self.layer.entities}
        return self._entity_index[resource_id]

    def _writer(self, schema: str, table: str, columns: list[str]) -> TableWriter:
        writer = TableWriter(self.root, schema, table, columns)
        self._writers.append(writer)
        return writer

    def _emit(
        self,
        writer: TableWriter,
        record_id: str,
        expected_rows: int,
        row: dict,
        corruptible: dict[str, str],
        fk_pools: dict[str, list[str]] | None = None,
    ) -> None:
        corrupted = self.noise.apply_row(
            writer.table, record_id, expected_rows, row, corruptible, fk_pools
        )
        writer.write([corrupted.get(column) for column in writer.columns])

    # -- cross-system identifiers (section 3.1 of the spec) ----------------------------------------

    def crm_id(self, party: dict) -> str:
        return (
            f"CRM-{party['index']:07d}"
            if party["kind"] == "retail"
            else f"CRM-C{party['index']:06d}"
        )

    def core_id(self, party: dict) -> str:
        base = (
            10_000_000 + party["index"]
            if party["kind"] == "retail"
            else 90_000_000 + party["index"]
        )
        return str(base)

    def beneficiary_id(self, party: dict) -> str:
        return f"BEN{party['index']:08d}"

    def obligor_id(self, party: dict) -> str:
        return f"OBL-{party['index']:05d}-{party.get('country', 'GB')}"

    def dwh_key(self, party: dict) -> str:
        return str(party["index"])


def generate(root: Path, tier: str = "medium", scale: float = 1.0) -> Manifest:
    root.mkdir(parents=True, exist_ok=True)
    return BankGenerator(root, tier, scale).build()
