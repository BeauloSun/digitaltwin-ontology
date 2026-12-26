"""Bank demo memberships and a small, reproducible set of public-data joins."""

from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

_PROJECTS = {
    "top-customer": ("retail", "corporate"),
    "top-trading": ("markets", "treasury"),
    "top-cust-retail": ("retail",),
    "top-cust-corp": ("corporate",),
    "top-deposit": ("retail", "corporate"),
    "top-branch": ("retail", "corporate", "treasury"),
    "top-property": ("corporate", "treasury"),
    "top-instrument": ("markets",),
    "top-counterparty": ("markets", "treasury"),
    "top-derivative": ("markets",),
    "top-repo": ("markets", "treasury"),
    "top-icloan": ("treasury",),
    "top-portfolio": ("wealth",),
}


def bank_edges(
    topics: dict[str, list[str]],
    props: dict[str, dict[str, str]],
    source: Path | None = None,
) -> Iterable[tuple[str, str, str]]:
    """Use project roles for membership and unambiguous references for entity links."""

    def index(topic: str, *fields: str) -> dict[str, str]:
        matches: dict[str, set[str]] = defaultdict(set)
        for entity in topics.get(topic, ()):
            for field in fields:
                value = props[entity].get(field)
                if value:
                    matches[value].add(entity)
        # Duplicate customer names occur in this dataset. Never pick one arbitrarily.
        return {value: next(iter(ids)) for value, ids in matches.items() if len(ids) == 1}

    branches = index("top-branch", "branch_code")
    employees = index("top-employee", "employee_number")
    deposits = index("top-deposit", "product_code")
    instruments = index("top-instrument", "isin", "instrument_name")
    issuers = index("top-cust-corp", "legal_name")
    corporate = set(topics.get("top-cust-corp", ()))
    customers = corporate.union(topics.get("top-cust-retail", ()))
    counterparties = set(topics.get("top-counterparty", ()))
    edges: set[tuple[str, str, str]] = set()

    def link(entity: str | None, relation: str, target: str | None) -> None:
        if entity and target and entity != target:
            edges.add((entity, relation, target))

    def member(entity: str | None, project: str) -> None:
        link(entity, "Member of", "proj-" + project)

    for topic, projects in _PROJECTS.items():
        for entity in topics.get(topic, ()):
            for project in projects:
                member(entity, project)

    for customer in topics.get("top-cust-retail", ()):
        row = props[customer]
        link(customer, "Banks at", branches.get(row.get("primary_branch_code", "")))
        if row.get("segment") == "private":
            member(customer, "wealth")
    for company in corporate:
        manager = employees.get(props[company].get("relationship_manager_code", ""))
        link(company, "Managed by", manager)
        member(manager, "corporate")

    for employee in topics.get("top-employee", ()):
        row = props[employee]
        department = row.get("department", "")
        project = {
            "Retail Banking": "retail",
            "Corporate Banking": "corporate",
            "Markets": "markets",
            "Private Wealth": "wealth",
            "Operations": "retail",
            "Technology": "retail",
        }.get(department, "treasury")
        member(employee, project)
        link(employee, "Works at", branches.get(row.get("branch_code", "")))
        link(employee, "Reports to", employees.get(row.get("manager_employee_number", "")))

    for account in topics.get("top-account", ()):
        row = props[account]
        holder = row.get("holder_reference", "")
        member(account, "corporate" if holder in corporate else "retail")
        if holder in customers:
            link(account, "Held by", holder)
        link(account, "Booked at", branches.get(row.get("branch_code", "")))
        link(account, "Uses product", deposits.get(row.get("product_code", "")))
    for loan in topics.get("top-loan", ()):
        borrower = props[loan].get("borrower_reference", "")
        member(loan, "corporate" if borrower in corporate else "retail")
        member(loan, "treasury")
        if borrower in customers:
            link(loan, "Lent to", borrower)
    for agreement in topics.get("top-icloan", ()):
        row = props[agreement]
        link(agreement, "Funded by", branches.get(row.get("lender_entity_code", "")))
        link(agreement, "Lent to", branches.get(row.get("borrower_entity_code", "")))

    for instrument in topics.get("top-instrument", ()):
        issuer = issuers.get(props[instrument].get("issuer_name", ""))
        link(instrument, "Issued by", issuer)
        member(issuer, "markets")
    for topic, field, relation in (
        ("top-derivative", "underlying_reference", "Tracks"),
        ("top-repo", "collateral_description", "Secured by"),
    ):
        for trade in topics.get(topic, ()):
            row = props[trade]
            counterparty = row.get("counterparty_reference", "")
            if counterparty in counterparties:
                link(trade, "Trades with", counterparty)
            link(trade, relation, instruments.get(row.get(field, "")))
    for portfolio in topics.get("top-portfolio", ()):
        advisor = employees.get(props[portfolio].get("advisor_employee_number", ""))
        link(portfolio, "Advised by", advisor)
        member(advisor, "wealth")

    if source is not None:
        facilities = index("top-loan", "facility_reference")
        properties = index("top-property", "property_reference")
        with (source / "source_realestate.coll_pledge.csv").open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                loan = facilities.get(row["facility_reference"])
                link(loan, "Secured by", properties.get(row["property_reference"]))

        portfolios = index("top-portfolio", "portfolio_reference")
        holdings: dict[str, set[str]] = defaultdict(set)
        with (source / "source_pwm.pwm_holding.csv").open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                portfolio = portfolios.get(row["portfolio_reference"])
                asset = instruments.get(row["instrument_isin"])
                # Two distinct example holdings per portfolio keep the demo legible.
                if portfolio and asset and len(holdings[portfolio]) < 2:
                    holdings[portfolio].add(asset)
                    link(portfolio, "Holds", asset)
                    member(asset, "wealth")

    return sorted(edges)
