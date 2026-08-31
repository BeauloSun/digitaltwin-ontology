"""Bank source systems, documents and finalisation.

Split from bank.py purely for file size; mixed into BankGenerator. Nineteen schemas, each with
its own identifier scheme and its own format conventions, so that joining them is genuinely hard
(see the identity section of bank_data_description.md).
"""

from __future__ import annotations

from datetime import date, timedelta

from .common import (
    AS_OF,
    HISTORY_END,
    HISTORY_START,
    LatentRelationship,
    business_days,
    daterange,
    random_date,
)


class BankSourcesMixin:
    # -- dispatch ------------------------------------------------------------------------------

    def _build_sources(self) -> None:
        self._source_crm()
        self._source_corebank()
        self._source_payments()
        self._source_deposits()
        self._source_loans()
        self._source_realestate()
        self._source_markets()
        self._source_fx()
        self._source_otc()
        self._source_derivatives()
        self._source_cds()
        self._source_secfunding()
        self._source_mlo()
        self._source_liquidity()
        self._source_creditrisk()
        self._source_intercompany()
        self._source_hr()
        self._source_pwm()
        self._source_dwh()

    # -- 1. CRM ---------------------------------------------------------------------------------

    def _source_crm(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_crm"]
        rng = self.streams.get("source:crm")
        writer = self._writer(
            "source_crm",
            "crm_customer",
            [
                "crm_party_id",
                "party_type",
                "party_name",
                "date_of_birth",
                "national_id",
                "country",
                "segment",
                "beneficial_owner_id",
                "primary_branch_code",
                "email",
                "phone",
                "address_line",
                "onboarded_on",
                "run_date",
            ],
        )
        parties = self.parties
        rows = len(parties)
        pool = [self.crm_id(item) for item in parties]
        for party in parties:
            entity = self._entity(party["id"])
            record_id = self.crm_id(party)
            owner = None
            if party["kind"] == "corporate" and party.get("owner"):
                owner_party = next(
                    (item for item in self.retail if item["id"] == party["owner"]), None
                )
                owner = self.crm_id(owner_party) if owner_party else None
            name = (
                fmt.format_name(party["given"], party["surname"])
                if party["kind"] == "retail"
                else party["name"]
            )
            self._emit(
                writer,
                record_id,
                rows,
                {
                    "crm_party_id": record_id,
                    "party_type": party["kind"],
                    "party_name": name,
                    "date_of_birth": fmt.format_date(entity.properties.get("date_of_birth")),
                    "national_id": entity.properties.get("national_id"),
                    "country": party.get("country"),
                    "segment": entity.properties.get("segment"),
                    "beneficial_owner_id": owner,
                    "primary_branch_code": entity.properties.get("primary_branch_code"),
                    "email": entity.properties.get("contact_email"),
                    "phone": entity.properties.get("contact_phone"),
                    "address_line": entity.properties.get("address_line"),
                    "onboarded_on": fmt.format_date(entity.properties.get("onboarded_on")),
                    "run_date": AS_OF.isoformat(),
                },
                {
                    "party_name": "name",
                    "address_line": "address",
                    "phone": "text",
                    "national_id": "text",
                    "beneficial_owner_id": "fk",
                },
                {"beneficial_owner_id": pool},
            )
        self._junk_rows(writer, rows, lambda index: {"crm_party_id": f"CRM-T{index:06d}"})

        note_writer = self._writer(
            "source_crm",
            "crm_interaction_note",
            ["note_id", "crm_party_id", "noted_on", "channel", "note_text", "run_date"],
        )
        count = self.n(6_000)
        for index in range(1, count + 1):
            party = rng.choice(parties)
            day = random_date(rng)
            note_writer.write(
                [
                    f"CN-{index:06d}",
                    self.crm_id(party),
                    fmt.format_date(day),
                    rng.choice(("branch", "phone", "email", "portal", "relationship visit")),
                    rng.choice(
                        (
                            "Client called to update contact details.",
                            "Discussed refinancing options; referred to corporate desk.",
                            "Complaint logged and resolved at first contact.",
                            "Requested statements for the last two years.",
                            "Confirmed change of registered address.",
                        )
                    ),
                    day.isoformat(),
                ]
            )

        contact_writer = self._writer(
            "source_crm",
            "crm_contact",
            ["contact_id", "crm_party_id", "contact_name", "role", "email", "phone", "run_date"],
        )
        for index in range(1, self.n(2_400) + 1):
            party = rng.choice(parties)
            given, surname = (
                rng.choice(("Alex", "Sam", "Robin", "Jo", "Chris")),
                rng.choice(("Taylor", "Morgan", "Reed", "Palmer", "Shaw")),
            )
            contact_writer.write(
                [
                    f"CC-{index:06d}",
                    self.crm_id(party),
                    fmt.format_name(given, surname),
                    rng.choice(("director", "CFO", "treasurer", "authorised signatory")),
                    f"{given.lower()}.{surname.lower()}@example.com",
                    self._phone(rng),
                    AS_OF.isoformat(),
                ]
            )

    # -- 2. core banking -------------------------------------------------------------------------

    def _source_corebank(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_corebank"]
        rng = self.streams.get("source:corebank")
        customer_writer = self._writer(
            "source_corebank",
            "cb_customer",
            ["customer_id", "customer_name", "date_of_birth", "country", "status", "run_date"],
        )
        parties = self.parties
        rows = len(parties)
        for party in parties:
            entity = self._entity(party["id"])
            record_id = self.core_id(party)
            name = (
                fmt.format_name(party["given"], party["surname"])
                if party["kind"] == "retail"
                else party["name"].upper()
            )
            self._emit(
                customer_writer,
                record_id,
                rows,
                {
                    "customer_id": record_id,
                    "customer_name": name,
                    "date_of_birth": fmt.format_date(entity.properties.get("date_of_birth")),
                    "country": party.get("country"),
                    "status": "ACTIVE",
                    "run_date": AS_OF.isoformat(),
                },
                {"customer_name": "name", "date_of_birth": "date", "country": "text"},
            )

        account_writer = self._writer(
            "source_corebank",
            "cb_account",
            [
                "account_id",
                "account_number",
                "customer_id",
                "product_code",
                "currency",
                "opened_on",
                "closed_on",
                "status",
                "branch_code",
                "balance_minor",
                "run_date",
            ],
        )
        holder_writer = self._writer(
            "source_corebank",
            "cb_account_holder",
            ["holder_id", "account_id", "customer_id", "holder_role", "since", "run_date"],
        )
        account_rows = len(self.accounts)
        customer_pool = [self.core_id(item) for item in parties]
        for account in self.accounts:
            entity = self._entity(account["id"])
            holder = next(item for item in parties if item["id"] == account["holder"])
            record_id = f"ACC{account['index']:07d}"
            status = entity.properties["status"]
            closed = entity.properties["closed_on"]
            if status == "closed" and self.noise.is_stale("cb_account", record_id, account_rows):
                status, closed = "active", None  # closed account still shows as open
            self._emit(
                account_writer,
                record_id,
                account_rows,
                {
                    "account_id": record_id,
                    "account_number": entity.properties["account_number"],
                    "customer_id": self.core_id(holder),
                    "product_code": entity.properties["product_code"],
                    "currency": entity.properties["currency"],
                    "opened_on": fmt.format_date(entity.properties["opened_on"]),
                    "closed_on": fmt.format_date(closed),
                    "status": status.upper(),
                    "branch_code": entity.properties["branch_code"],
                    "balance_minor": fmt.format_amount(entity.properties["balance_asof"]),
                    "run_date": AS_OF.isoformat(),
                },
                {"customer_id": "fk", "balance_minor": "amount", "status": "text"},
                {"customer_id": customer_pool},
            )
            holder_writer.write(
                [
                    f"HD{account['index']:07d}",
                    record_id,
                    self.core_id(holder),
                    "primary",
                    fmt.format_date(entity.properties["opened_on"]),
                    AS_OF.isoformat(),
                ]
            )
            # joint holders: a second party on ~8% of accounts
            if rng.random() < 0.08:
                second = rng.choice(parties)
                holder_writer.write(
                    [
                        f"HD{account['index']:07d}B",
                        record_id,
                        self.core_id(second),
                        "joint",
                        fmt.format_date(entity.properties["opened_on"]),
                        AS_OF.isoformat(),
                    ]
                )
                self.sealed.add(
                    LatentRelationship(
                        second["id"],
                        account["id"],
                        "owns_account",
                        ["source_corebank.cb_account_holder"],
                    )
                )

        # the volume table: two years of transactions
        txn_writer = self._writer(
            "source_corebank",
            "cb_transaction",
            [
                "txn_id",
                "account_id",
                "run_date",
                "run_ts",
                "amount_minor",
                "currency",
                "direction",
                "counterparty_name",
                "narrative",
                "channel",
            ],
        )
        narratives = (
            "CARD PURCHASE",
            "DIRECT DEBIT",
            "STANDING ORDER",
            "FASTER PAYMENT",
            "SALARY",
            "ATM WITHDRAWAL",
            "INTEREST",
            "FEE",
            "TRANSFER",
            "CHEQUE",
        )
        counterparty_names = [item["name"] for item in self.counterparties] + [
            item["name"] for item in self.corporates[:200]
        ]
        target = self.n(3_000_000)
        per_account = max(1, target // max(1, len(self.accounts)))
        txn_index = 0
        for account in self.accounts:
            for _ in range(per_account):
                txn_index += 1
                day = random_date(rng)
                txn_writer.write(
                    [
                        txn_index,
                        f"ACC{account['index']:07d}",
                        day.isoformat(),
                        f"{day.isoformat()}T{rng.randrange(24):02d}:{rng.randrange(60):02d}:00",
                        int(round(rng.uniform(-8_000, 12_000) * 100)),
                        account["currency"],
                        rng.choice(("DR", "CR")),
                        rng.choice(counterparty_names) if counterparty_names else "",
                        rng.choice(narratives),
                        rng.choice(("card", "online", "branch", "mobile", "batch")),
                    ]
                )

    # -- 3. payments -----------------------------------------------------------------------------

    def _source_payments(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_payments"]
        rng = self.streams.get("source:payments")
        writer = self._writer(
            "source_payments",
            "pay_instruction",
            [
                "instruction_id",
                "run_date",
                "value_date",
                "beneficiary_id",
                "beneficiary_name",
                "ordering_party_name",
                "amount",
                "currency",
                "swift_bic",
                "purpose_code",
                "status",
            ],
        )
        parties = self.parties
        count = self.n(400_000)
        for index in range(1, count + 1):
            beneficiary = rng.choice(parties)
            ordering = rng.choice(parties)
            day = random_date(rng)
            writer.write(
                [
                    f"PI{index:08d}",
                    day.isoformat(),
                    fmt.format_date(day + timedelta(days=rng.randrange(0, 3))),
                    self.beneficiary_id(beneficiary),
                    fmt.format_name(beneficiary["given"], beneficiary["surname"]),
                    fmt.format_name(ordering["given"], ordering["surname"]),
                    fmt.format_amount(round(rng.uniform(10, 4_000_000), 2)),
                    rng.choice(("GBP", "USD", "EUR")),
                    f"MERI{rng.choice(('GB', 'DE', 'US'))}2L",
                    rng.choice(("SALA", "SUPP", "TRAD", "INTC", "LOAN")),
                    rng.choices(
                        ("settled", "settled", "returned", "pending"), weights=(80, 12, 5, 3)
                    )[0],
                ]
            )
            if index % 40 == 0:
                self.sealed.add(
                    LatentRelationship(
                        ordering["id"],
                        beneficiary["id"],
                        "pays",
                        ["source_payments.pay_instruction"],
                    )
                )

        ref_writer = self._writer(
            "source_payments",
            "pay_counterparty_ref",
            ["ref_id", "beneficiary_id", "counterparty_name", "swift_bic", "country", "run_date"],
        )
        for index, counterparty in enumerate(self.counterparties, start=1):
            ref_writer.write(
                [
                    f"PC{index:05d}",
                    f"BEN{90_000_000 + index}",
                    counterparty["name"].upper(),
                    f"{counterparty['name'][:4].upper()}{counterparty['country']}2L",
                    counterparty["country"],
                    AS_OF.isoformat(),
                ]
            )

    # -- 4. deposits -----------------------------------------------------------------------------

    def _source_deposits(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_deposits"]
        rng = self.streams.get("source:deposits")
        product_writer = self._writer(
            "source_deposits",
            "dep_product",
            [
                "product_code",
                "product_name",
                "product_family",
                "currency",
                "base_rate",
                "minimum_balance",
                "term_months",
                "launched_on",
                "withdrawn_on",
                "run_date",
            ],
        )
        for deposit in self.deposits:
            entity = self._entity(deposit["id"])
            product_writer.write(
                [
                    entity.properties["product_code"],
                    entity.properties["product_name"],
                    entity.properties["product_family"],
                    entity.properties["currency"],
                    entity.properties["base_rate"],
                    fmt.format_amount(entity.properties["minimum_balance"]),
                    entity.properties["term_months"],
                    fmt.format_date(entity.properties["launched_on"]),
                    fmt.format_date(entity.properties["withdrawn_on"]),
                    AS_OF.isoformat(),
                ]
            )
        placement_writer = self._writer(
            "source_deposits",
            "dep_placement",
            [
                "placement_id",
                "customer_id",
                "product_code",
                "amount",
                "currency",
                "placed_on",
                "matures_on",
                "rate",
                "run_date",
            ],
        )
        for index in range(1, self.n(3_000) + 1):
            party = rng.choice(self.parties)
            product = rng.choice(self.deposits)
            placed = random_date(rng)
            placement_writer.write(
                [
                    f"DPL{index:06d}",
                    self.core_id(party),
                    product["code"],
                    fmt.format_amount(round(rng.uniform(1_000, 5_000_000), 2)),
                    product["currency"],
                    fmt.format_date(placed),
                    fmt.format_date(placed + timedelta(days=rng.choice((30, 90, 180, 365)))),
                    round(rng.uniform(0.2, 5.5), 3),
                    placed.isoformat(),
                ]
            )

    # -- 5. loans --------------------------------------------------------------------------------

    def _source_loans(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_loans"]
        rng = self.streams.get("source:loans")
        facility_writer = self._writer(
            "source_loans",
            "loan_facility",
            [
                "facility_id",
                "facility_reference",
                "borrower_id",
                "borrower_name",
                "facility_type",
                "currency",
                "principal",
                "outstanding",
                "interest_rate",
                "origination_date",
                "maturity_date",
                "status",
                "run_date",
            ],
        )
        rows = len(self.loans)
        borrower_pool = [self.obligor_id(item) for item in self.parties]
        for loan in self.loans:
            entity = self._entity(loan["id"])
            borrower = next(item for item in self.parties if item["id"] == loan["borrower"])
            record_id = f"FC{loan['index']:06d}"
            self._emit(
                facility_writer,
                record_id,
                rows,
                {
                    "facility_id": record_id,
                    "facility_reference": loan["ref"],
                    "borrower_id": self.obligor_id(borrower),
                    "borrower_name": borrower["name"].upper(),
                    "facility_type": entity.properties["facility_type"],
                    "currency": entity.properties["currency"],
                    "principal": entity.properties["principal_amount"],
                    "outstanding": entity.properties["outstanding_amount"],
                    "interest_rate": entity.properties["interest_rate"],
                    "origination_date": fmt.format_date(entity.properties["origination_date"]),
                    "maturity_date": fmt.format_date(entity.properties["maturity_date"]),
                    "status": entity.properties["status"],
                    "run_date": AS_OF.isoformat(),
                },
                {
                    "borrower_id": "fk",
                    "borrower_name": "name",
                    "principal": "amount",
                    "outstanding": "amount",
                    "status": "text",
                },
                {"borrower_id": borrower_pool},
            )
        drawdown_writer = self._writer(
            "source_loans",
            "loan_drawdown",
            ["drawdown_id", "facility_id", "drawn_on", "amount", "currency", "run_date"],
        )
        schedule_writer = self._writer(
            "source_loans",
            "loan_repayment_schedule",
            [
                "schedule_id",
                "facility_id",
                "due_on",
                "principal_due",
                "interest_due",
                "paid_flag",
                "run_date",
            ],
        )
        for loan in self.loans:
            for offset in range(rng.randrange(1, 4)):
                day = random_date(rng)
                drawdown_writer.write(
                    [
                        f"DD{loan['index']:06d}{offset}",
                        f"FC{loan['index']:06d}",
                        fmt.format_date(day),
                        round(loan["principal"] * rng.uniform(0.1, 0.6), 2),
                        loan["currency"],
                        day.isoformat(),
                    ]
                )
            for period in range(self.n(24)):
                due = HISTORY_START + timedelta(days=30 * period)
                if due > HISTORY_END:
                    break
                schedule_writer.write(
                    [
                        f"SC{loan['index']:06d}{period:03d}",
                        f"FC{loan['index']:06d}",
                        fmt.format_date(due),
                        round(loan["principal"] / 60, 2),
                        round(loan["principal"] * 0.0004, 2),
                        "Y" if rng.random() < 0.94 else "N",
                        due.isoformat(),
                    ]
                )
        note_writer = self._writer(
            "source_loans",
            "loan_covenant_note",
            ["note_id", "facility_id", "noted_on", "note_text", "document_key", "run_date"],
        )
        self._covenant_writer = note_writer

    # -- 6. real estate and collateral ------------------------------------------------------------

    def _source_realestate(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_realestate"]
        rng = self.streams.get("source:realestate")
        property_writer = self._writer(
            "source_realestate",
            "re_property",
            [
                "property_id",
                "property_reference",
                "address_line",
                "city",
                "country",
                "property_type",
                "title_deed_reference",
                "run_date",
            ],
        )
        rows = len(self.properties)
        for item in self.properties:
            entity = self._entity(item["id"])
            self._emit(
                property_writer,
                item["ref"],
                rows,
                {
                    "property_id": f"RP{item['ref'][3:]}",
                    "property_reference": item["ref"],
                    "address_line": entity.properties["address_line"],
                    "city": entity.properties["city"],
                    "country": entity.properties["country"],
                    "property_type": entity.properties["property_type"],
                    "title_deed_reference": entity.properties["title_deed_reference"],
                    "run_date": AS_OF.isoformat(),
                },
                {"address_line": "address", "city": "text", "property_type": "text"},
            )
        valuation_writer = self._writer(
            "source_realestate",
            "re_valuation",
            [
                "valuation_id",
                "property_reference",
                "valued_on",
                "amount",
                "currency",
                "valuer",
                "basis",
                "run_date",
            ],
        )
        for index, item in enumerate(self.properties, start=1):
            for offset in range(self.n(8)):
                day = random_date(rng, date(2019, 1, 1), HISTORY_END)
                valuation_writer.write(
                    [
                        f"VL{index:05d}{offset:02d}",
                        item["ref"],
                        fmt.format_date(day),
                        round(rng.uniform(180_000, 44_000_000), 2),
                        "GBP",
                        rng.choice(("Hartley & Co", "Brackman", "Vance Valuers", "internal")),
                        rng.choice(("market value", "vacant possession", "investment")),
                        day.isoformat(),
                    ]
                )
        pledge_writer = self._writer(
            "source_realestate",
            "coll_pledge",
            [
                "pledge_id",
                "property_reference",
                "facility_reference",
                "charge_rank",
                "registered_on",
                "run_date",
            ],
        )
        pledge_index = 0
        for loan in self.loans:
            for rank, property_id in enumerate(loan["collateral"], start=1):
                pledge_index += 1
                item = next(p for p in self.properties if p["id"] == property_id)
                day = random_date(rng)
                pledge_writer.write(
                    [
                        f"PL{pledge_index:06d}",
                        item["ref"],
                        loan["ref"],
                        rank,
                        fmt.format_date(day),
                        day.isoformat(),
                    ]
                )

    # -- 7. markets ------------------------------------------------------------------------------

    def _source_markets(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_markets"]
        rng = self.streams.get("source:markets")
        instrument_writer = self._writer(
            "source_markets",
            "mkt_instrument",
            [
                "instrument_id",
                "instrument_name",
                "isin",
                "cusip",
                "sedol",
                "asset_class",
                "issuer_name",
                "currency",
                "maturity_date",
                "coupon_rate",
                "run_date",
            ],
        )
        rows = len(self.instruments)
        for item in self.instruments:
            entity = self._entity(item["id"])
            record_id = f"IN{item['index']:06d}"
            self._emit(
                instrument_writer,
                record_id,
                rows,
                {
                    "instrument_id": record_id,
                    "instrument_name": entity.properties["instrument_name"],
                    "isin": entity.properties["isin"],
                    "cusip": entity.properties["cusip"],
                    "sedol": entity.properties["sedol"],
                    "asset_class": entity.properties["asset_class"],
                    "issuer_name": entity.properties["issuer_name"],
                    "currency": entity.properties["currency"],
                    "maturity_date": fmt.format_date(entity.properties["maturity_date"]),
                    "coupon_rate": entity.properties["coupon_rate"],
                    "run_date": AS_OF.isoformat(),
                },
                {"instrument_name": "text", "issuer_name": "name", "isin": "text"},
            )
        # the same instrument listed on several exchanges under different local tickers
        listing_writer = self._writer(
            "source_markets",
            "mkt_listing",
            [
                "listing_id",
                "instrument_id",
                "exchange_code",
                "local_ticker",
                "currency",
                "listed_on",
                "run_date",
            ],
        )
        from .bank import EXCHANGES

        listing_index = 0
        for item in self.instruments:
            for exchange in rng.sample(EXCHANGES, rng.randrange(1, 4)):
                listing_index += 1
                day = random_date(rng, date(2010, 1, 1), HISTORY_END)
                listing_writer.write(
                    [
                        f"LS{listing_index:06d}",
                        f"IN{item['index']:06d}",
                        exchange,
                        f"{item['name'].split()[0][:4].upper()}{rng.randrange(10, 99)}",
                        item["currency"],
                        fmt.format_date(day),
                        day.isoformat(),
                    ]
                )
        price_writer = self._writer(
            "source_markets",
            "mkt_price_daily",
            ["price_id", "instrument_id", "run_date", "close_price", "currency", "volume"],
        )
        price_index = 0
        for item in self.instruments:
            level = rng.uniform(4, 480)
            for day in business_days():
                level = max(0.4, level * rng.gauss(1.0, 0.012))
                price_index += 1
                price_writer.write(
                    [
                        price_index,
                        f"IN{item['index']:06d}",
                        day.isoformat(),
                        round(level, 4),
                        item["currency"],
                        rng.randrange(1_000, 4_000_000),
                    ]
                )

    # -- 8. FX -----------------------------------------------------------------------------------

    def _source_fx(self) -> None:
        rng = self.streams.get("source:fx")
        from .bank import CURRENCIES

        pair_writer = self._writer(
            "source_fx",
            "fx_pair",
            ["pair_code", "base_currency", "quote_currency", "active_flag", "run_date"],
        )
        pairs = []
        for base in CURRENCIES:
            for quote in CURRENCIES:
                if base == quote:
                    continue
                if len(pairs) >= self.n(42):
                    break
                pairs.append((base, quote))
        for base, quote in pairs:
            pair_writer.write([f"{base}{quote}", base, quote, "Y", AS_OF.isoformat()])

        rate_writer = self._writer(
            "source_fx",
            "fx_rate_daily",
            ["rate_id", "pair_code", "run_date", "run_ts", "mid_rate", "bid", "ask", "source"],
        )
        rate_index = 0
        for base, quote in pairs:
            level = rng.uniform(0.4, 160.0)
            for day in daterange():
                level = max(0.01, level * rng.gauss(1.0, 0.004))
                spread = level * 0.0006
                rate_index += 1
                # global time-zone differences leave a few empty snapshots (D-12)
                blank = rng.random() < 0.004
                rate_writer.write(
                    [
                        rate_index,
                        f"{base}{quote}",
                        day.isoformat(),
                        f"{day.isoformat()}T16:00:00",
                        "" if blank else round(level, 6),
                        "" if blank else round(level - spread, 6),
                        "" if blank else round(level + spread, 6),
                        rng.choice(("REUTERS", "BLOOMBERG", "INTERNAL")),
                    ]
                )

    # -- 9. OTC ----------------------------------------------------------------------------------

    def _source_otc(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_otc"]
        rng = self.streams.get("source:otc")
        trade_writer = self._writer(
            "source_otc",
            "otc_trade",
            [
                "trade_id",
                "trade_reference",
                "counterparty_name",
                "product",
                "notional",
                "currency",
                "traded_on",
                "trader_employee_number",
                "instrument_ref",
                "run_date",
            ],
        )
        traders = [
            item for item in self.employees if item["title"] in {"Trader", "Head of Desk"}
        ] or self.employees
        desks = {
            item["id"]: rng.sample(
                self.counterparties, min(len(self.counterparties), rng.randrange(3, 10))
            )
            for item in traders
        }
        for index in range(1, self.n(8_000) + 1):
            trader = rng.choice(traders)
            counterparty = rng.choice(desks[trader["id"]])
            instrument = rng.choice(self.instruments)
            day = random_date(rng)
            trade_writer.write(
                [
                    f"OT{index:07d}",
                    f"OTC-{day.year}-{index:06d}",
                    counterparty["name"].upper(),
                    rng.choice(("swap", "option", "forward", "swaption")),
                    round(rng.uniform(100_000, 220_000_000), 2),
                    rng.choice(("GBP", "USD", "EUR")),
                    fmt.format_date(day),
                    trader["number"],
                    self._entity(instrument["id"]).properties["isin"],
                    day.isoformat(),
                ]
            )
            self.sealed.add(
                LatentRelationship(
                    trader["id"],
                    counterparty["id"],
                    "trades_with",
                    ["source_otc.otc_trade.trader_employee_number"],
                )
            )
        note_writer = self._writer(
            "source_otc",
            "otc_confirmation_note",
            [
                "note_id",
                "trade_reference",
                "confirmed_on",
                "note_text",
                "document_key",
                "run_date",
            ],
        )
        self._confirmation_writer = note_writer

    # -- 10. derivatives ---------------------------------------------------------------------------

    def _source_derivatives(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_derivatives"]
        rng = self.streams.get("source:derivatives")
        contract_writer = self._writer(
            "source_derivatives",
            "drv_contract",
            [
                "contract_id",
                "trade_reference",
                "counterparty_id",
                "counterparty_name",
                "product_type",
                "notional",
                "currency",
                "trade_date",
                "maturity_date",
                "underlying_reference",
                "clearing_status",
                "run_date",
            ],
        )
        rows = len(self.derivatives)
        counterparty_pool = [f"CP{item['index']:05d}" for item in self.counterparties]
        for contract in self.derivatives:
            entity = self._entity(contract["id"])
            counterparty = next(
                item for item in self.counterparties if item["id"] == contract["counterparty"]
            )
            record_id = f"DC{contract['index']:06d}"
            self._emit(
                contract_writer,
                record_id,
                rows,
                {
                    "contract_id": record_id,
                    "trade_reference": contract["ref"],
                    "counterparty_id": f"CP{counterparty['index']:05d}",
                    "counterparty_name": counterparty["name"].upper(),
                    "product_type": entity.properties["product_type"],
                    "notional": entity.properties["notional_amount"],
                    "currency": entity.properties["currency"],
                    "trade_date": fmt.format_date(entity.properties["trade_date"]),
                    "maturity_date": fmt.format_date(entity.properties["maturity_date"]),
                    "underlying_reference": entity.properties["underlying_reference"],
                    "clearing_status": entity.properties["clearing_status"],
                    "run_date": AS_OF.isoformat(),
                },
                {
                    "counterparty_id": "fk",
                    "counterparty_name": "name",
                    "notional": "amount",
                    "underlying_reference": "text",
                },
                {"counterparty_id": counterparty_pool},
            )
        leg_writer = self._writer(
            "source_derivatives",
            "drv_leg",
            [
                "leg_id",
                "contract_id",
                "leg_type",
                "rate_basis",
                "spread_bp",
                "currency",
                "payment_frequency",
                "run_date",
            ],
        )
        valuation_writer = self._writer(
            "source_derivatives",
            "drv_valuation_daily",
            ["valuation_id", "contract_id", "run_date", "mark_to_market", "currency", "pv01"],
        )
        valuation_index = 0
        for contract in self.derivatives:
            for leg in ("pay", "receive"):
                leg_writer.write(
                    [
                        f"LG{contract['index']:06d}{leg[0].upper()}",
                        f"DC{contract['index']:06d}",
                        leg,
                        rng.choice(("SONIA", "SOFR", "ESTR", "FIXED")),
                        rng.randrange(-40, 220),
                        self._entity(contract["id"]).properties["currency"],
                        rng.choice(("1M", "3M", "6M", "1Y")),
                        AS_OF.isoformat(),
                    ]
                )
            level = rng.uniform(-4_000_000, 4_000_000)
            for day in business_days():
                level = level * rng.gauss(1.0, 0.02)
                valuation_index += 1
                valuation_writer.write(
                    [
                        valuation_index,
                        f"DC{contract['index']:06d}",
                        day.isoformat(),
                        round(level, 2),
                        self._entity(contract["id"]).properties["currency"],
                        round(rng.uniform(-9_000, 9_000), 2),
                    ]
                )

    # -- 11. CDS -----------------------------------------------------------------------------------

    def _source_cds(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_cds"]
        rng = self.streams.get("source:cds")
        reference_writer = self._writer(
            "source_cds",
            "cds_reference_entity",
            ["reference_id", "reference_name", "lei", "sector", "domicile", "run_date"],
        )
        references = self.counterparties[: self.n(120)] + self.corporates[: self.n(80)]
        for index, item in enumerate(references, start=1):
            entity = self._entity(item["id"])
            reference_writer.write(
                [
                    f"RE{index:05d}",
                    item["name"].upper(),
                    entity.properties.get("lei"),
                    entity.properties.get("industry_code", "financials"),
                    item.get("country", "GB"),
                    AS_OF.isoformat(),
                ]
            )
        contract_writer = self._writer(
            "source_cds",
            "cds_contract",
            [
                "cds_id",
                "reference_id",
                "counterparty_id",
                "notional",
                "currency",
                "traded_on",
                "maturity_on",
                "protection_direction",
                "run_date",
            ],
        )
        spread_writer = self._writer(
            "source_cds",
            "cds_spread_daily",
            ["spread_id", "reference_id", "run_date", "tenor", "spread_bp"],
        )
        for index, item in enumerate(references, start=1):
            counterparty = rng.choice(self.counterparties)
            day = random_date(rng)
            contract_writer.write(
                [
                    f"CD{index:05d}",
                    f"RE{index:05d}",
                    f"CP{counterparty['index']:05d}",
                    round(rng.uniform(1_000_000, 120_000_000), 2),
                    rng.choice(("USD", "EUR")),
                    fmt.format_date(day),
                    fmt.format_date(day + timedelta(days=rng.choice((1825, 3650)))),
                    rng.choice(("bought", "sold")),
                    day.isoformat(),
                ]
            )
            self.sealed.add(
                LatentRelationship(
                    counterparty["id"],
                    item["id"],
                    "references_credit",
                    ["source_cds.cds_contract", "source_cds.cds_reference_entity"],
                )
            )
            level = rng.uniform(25, 480)
            for day_value in business_days():
                level = max(4.0, level * rng.gauss(1.0, 0.02))
                spread_writer.write(
                    [
                        f"SP{index:05d}{day_value.strftime('%y%m%d')}",
                        f"RE{index:05d}",
                        day_value.isoformat(),
                        "5Y",
                        round(level, 2),
                    ]
                )

    # -- 12. secured funding -----------------------------------------------------------------------

    def _source_secfunding(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_secfunding"]
        rng = self.streams.get("source:secfunding")
        trade_writer = self._writer(
            "source_secfunding",
            "sf_repo_trade",
            [
                "repo_id",
                "trade_reference",
                "counterparty_id",
                "direction",
                "notional",
                "currency",
                "start_date",
                "end_date",
                "repo_rate",
                "run_date",
            ],
        )
        leg_writer = self._writer(
            "source_secfunding",
            "sf_collateral_leg",
            [
                "leg_id",
                "repo_id",
                "instrument_isin",
                "haircut_pct",
                "market_value",
                "currency",
                "run_date",
            ],
        )
        for repo in self.repos:
            entity = self._entity(repo["id"])
            counterparty = next(
                item for item in self.counterparties if item["id"] == repo["counterparty"]
            )
            trade_writer.write(
                [
                    f"RP{repo['index']:06d}",
                    repo["ref"],
                    f"CP{counterparty['index']:05d}",
                    entity.properties["direction"],
                    entity.properties["notional_amount"],
                    entity.properties["currency"],
                    fmt.format_date(entity.properties["start_date"]),
                    fmt.format_date(entity.properties["end_date"]),
                    entity.properties["repo_rate"],
                    AS_OF.isoformat(),
                ]
            )
            collateral = self._entity(repo["collateral"])
            leg_writer.write(
                [
                    f"CL{repo['index']:06d}",
                    f"RP{repo['index']:06d}",
                    collateral.properties["isin"],
                    round(rng.uniform(0.5, 12.0), 2),
                    round(rng.uniform(500_000, 300_000_000), 2),
                    entity.properties["currency"],
                    AS_OF.isoformat(),
                ]
            )

    # -- 13-14. MLO outflow and liquidity metrics --------------------------------------------------

    def _source_mlo(self) -> None:
        rng = self.streams.get("source:mlo")
        writer = self._writer(
            "source_mlo",
            "mlo_outflow_daily",
            [
                "outflow_id",
                "run_date",
                "bucket",
                "entity_code",
                "currency",
                "outflow_amount",
                "runoff_rate",
            ],
        )
        buckets = (
            "retail stable",
            "retail less stable",
            "operational deposits",
            "non-operational",
            "secured funding",
            "derivative outflows",
            "credit facilities",
            "liquidity facilities",
            "other contingent",
            "intragroup",
        )
        index = 0
        for day in daterange():
            for bucket in buckets:
                index += 1
                branch = rng.choice(self.branches)
                writer.write(
                    [
                        index,
                        day.isoformat(),
                        bucket,
                        branch["code"],
                        rng.choice(("GBP", "USD", "EUR")),
                        round(rng.uniform(1_000_000, 800_000_000), 2),
                        round(rng.uniform(0.03, 1.0), 4),
                    ]
                )

    def _source_liquidity(self) -> None:
        rng = self.streams.get("source:liquidity")
        writer = self._writer(
            "source_liquidity",
            "liq_metric_daily",
            ["metric_id", "run_date", "entity_code", "metric_code", "metric_value", "unit"],
        )
        metrics = (
            ("LCR", "%", 105.0, 190.0),
            ("NSFR", "%", 100.0, 160.0),
            ("HQLA", "m", 4_000.0, 38_000.0),
            ("SURVIVAL_DAYS", "days", 30.0, 180.0),
        )
        index = 0
        for day in daterange():
            for code, unit, low, high in metrics:
                index += 1
                writer.write(
                    [
                        index,
                        day.isoformat(),
                        rng.choice(self.branches)["code"],
                        code,
                        round(rng.uniform(low, high), 3),
                        unit,
                    ]
                )

    # -- 15. credit risk ---------------------------------------------------------------------------

    def _source_creditrisk(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_creditrisk"]
        rng = self.streams.get("source:creditrisk")
        rating_writer = self._writer(
            "source_creditrisk",
            "cr_obligor_rating",
            [
                "rating_id",
                "obligor_id",
                "obligor_name",
                "internal_grade",
                "pd_percent",
                "rated_on",
                "analyst_employee_number",
                "run_date",
            ],
        )
        obligors = self.corporates + self.counterparties
        analysts = [
            item for item in self.employees if item["title"] == "Credit Analyst"
        ] or self.employees
        rows = len(obligors)
        for index, obligor in enumerate(obligors, start=1):
            analyst = rng.choice(analysts)
            day = random_date(rng)
            record_id = f"CRR{index:06d}"
            self._emit(
                rating_writer,
                record_id,
                rows,
                {
                    "rating_id": record_id,
                    "obligor_id": self.obligor_id(obligor),
                    "obligor_name": obligor["name"].upper(),
                    "internal_grade": obligor.get("rating", rng.choice(("A", "BBB", "BB"))),
                    "pd_percent": round(rng.uniform(0.02, 14.0), 4),
                    "rated_on": fmt.format_date(day),
                    "analyst_employee_number": analyst["number"],
                    "run_date": day.isoformat(),
                },
                {"obligor_name": "name", "internal_grade": "rating", "pd_percent": "amount"},
            )
            self.sealed.add(
                LatentRelationship(
                    analyst["id"],
                    obligor["id"],
                    "rated",
                    ["source_creditrisk.cr_obligor_rating"],
                )
            )
        exposure_writer = self._writer(
            "source_creditrisk",
            "cr_exposure_daily",
            [
                "exposure_id",
                "run_date",
                "obligor_id",
                "product_class",
                "exposure_amount",
                "currency",
                "rwa_amount",
            ],
        )
        index = 0
        sampled = obligors[: self.n(700)]
        for obligor in sampled:
            level = rng.uniform(100_000, 90_000_000)
            for day in business_days():
                level = max(0.0, level * rng.gauss(1.0, 0.01))
                index += 1
                exposure_writer.write(
                    [
                        index,
                        day.isoformat(),
                        self.obligor_id(obligor),
                        rng.choice(("loans", "derivatives", "securities", "guarantees")),
                        round(level, 2),
                        "GBP",
                        round(level * rng.uniform(0.2, 1.5), 2),
                    ]
                )
        memo_writer = self._writer(
            "source_creditrisk",
            "cr_credit_memo",
            ["memo_id", "obligor_id", "written_on", "memo_text", "document_key", "run_date"],
        )
        self._memo_writer = memo_writer

    # -- 16. intercompany --------------------------------------------------------------------------

    def _source_intercompany(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_intercompany"]
        rng = self.streams.get("source:intercompany")
        agreement_writer = self._writer(
            "source_intercompany",
            "ic_loan_agreement",
            [
                "agreement_id",
                "agreement_reference",
                "lender_entity_code",
                "borrower_entity_code",
                "currency",
                "limit_amount",
                "effective_date",
                "expiry_date",
                "run_date",
            ],
        )
        balance_writer = self._writer(
            "source_intercompany",
            "ic_balance_daily",
            ["balance_id", "agreement_reference", "run_date", "drawn_amount", "currency", "rate"],
        )
        index = 0
        for agreement in self.icloans:
            entity = self._entity(agreement["id"])
            agreement_writer.write(
                [
                    f"ICA{agreement['index']:05d}",
                    agreement["ref"],
                    entity.properties["lender_entity_code"],
                    entity.properties["borrower_entity_code"],
                    entity.properties["currency"],
                    entity.properties["limit_amount"],
                    fmt.format_date(entity.properties["effective_date"]),
                    fmt.format_date(entity.properties["expiry_date"]),
                    AS_OF.isoformat(),
                ]
            )
            level = float(entity.properties["limit_amount"]) * rng.uniform(0.1, 0.9)
            for day in daterange():
                index += 1
                level = max(0.0, level * rng.gauss(1.0, 0.006))
                balance_writer.write(
                    [
                        index,
                        agreement["ref"],
                        day.isoformat(),
                        round(level, 2),
                        entity.properties["currency"],
                        round(rng.uniform(0.5, 7.0), 3),
                    ]
                )

    # -- 17. HR ------------------------------------------------------------------------------------

    def _source_hr(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_hr"]
        rng = self.streams.get("source:hr")
        employee_writer = self._writer(
            "source_hr",
            "hr_employee",
            [
                "employee_number",
                "employee_name",
                "job_title",
                "department",
                "hired_on",
                "terminated_on",
                "employment_status",
                "manager_employee_number",
                "run_date",
            ],
        )
        rows = len(self.employees)
        pool = [item["number"] for item in self.employees]
        for employee in self.employees:
            entity = self._entity(employee["id"])
            status = entity.properties["employment_status"]
            terminated = entity.properties["terminated_on"]
            if status == "left" and self.noise.is_stale("hr_employee", employee["id"], rows):
                status, terminated = "active", None
            manager = self.noise.maybe_dangling_fk(
                entity.properties["manager_employee_number"],
                "hr_employee",
                employee["id"],
                "manager_employee_number",
                rows,
                pool,
            )
            employee_writer.write(
                [
                    employee["number"],
                    fmt.format_name(employee["given"], employee["surname"]),
                    entity.properties["job_title"],
                    entity.properties["department"],
                    fmt.format_date(entity.properties["hired_on"]),
                    fmt.format_date(terminated),
                    status,
                    manager,
                    AS_OF.isoformat(),
                ]
            )
        assignment_writer = self._writer(
            "source_hr",
            "hr_assignment",
            [
                "assignment_id",
                "employee_number",
                "branch_code",
                "department",
                "valid_from",
                "run_date",
            ],
        )
        for index, employee in enumerate(self.employees, start=1):
            entity = self._entity(employee["id"])
            day = random_date(rng, date(2015, 1, 1), HISTORY_END)
            assignment_writer.write(
                [
                    f"HA{index:06d}",
                    employee["number"],
                    entity.properties["branch_code"],
                    entity.properties["department"],
                    fmt.format_date(day),
                    day.isoformat(),
                ]
            )
        absence_writer = self._writer(
            "source_hr",
            "hr_absence",
            [
                "absence_id",
                "employee_number",
                "absent_from",
                "absent_to",
                "absence_type",
                "run_date",
            ],
        )
        for index in range(1, self.n(3_400) + 1):
            employee = rng.choice(self.employees)
            start = random_date(rng)
            absence_writer.write(
                [
                    f"AB{index:06d}",
                    employee["number"],
                    fmt.format_date(start),
                    fmt.format_date(start + timedelta(days=rng.randrange(1, 15))),
                    rng.choice(("annual leave", "sickness", "training", "parental")),
                    start.isoformat(),
                ]
            )

    # -- 18. private wealth ------------------------------------------------------------------------

    def _source_pwm(self) -> None:
        from .bank import FORMATS

        fmt = FORMATS["source_pwm"]
        rng = self.streams.get("source:pwm")
        client_writer = self._writer(
            "source_pwm",
            "pwm_client",
            [
                "client_reference",
                "client_name",
                "domicile",
                "risk_profile",
                "onboarded_on",
                "masked_flag",
                "run_date",
            ],
        )
        rows = len(self.portfolios)
        for portfolio in self.portfolios:
            client = next(item for item in self.retail if item["id"] == portfolio["client"])
            entity = self._entity(portfolio["id"])
            # some PWM records are masked for data-security reasons; both approaches see the same
            # masking, so this is a shared difficulty, not an access difference (D-12)
            masked = rng.random() < 0.12
            name = (
                f"{client['given'][0]}*** {client['surname'][0]}***"
                if masked
                else fmt.format_name(client["given"], client["surname"])
            )
            client_writer.write(
                [
                    portfolio["ref"],
                    name,
                    client.get("country"),
                    entity.properties["risk_profile"],
                    fmt.format_date(entity.properties["inception_date"]),
                    "Y" if masked else "N",
                    AS_OF.isoformat(),
                ]
            )
        portfolio_writer = self._writer(
            "source_pwm",
            "pwm_portfolio",
            [
                "portfolio_id",
                "portfolio_reference",
                "client_reference",
                "mandate_type",
                "base_currency",
                "market_value",
                "advisor_employee_number",
                "run_date",
            ],
        )
        holding_writer = self._writer(
            "source_pwm",
            "pwm_holding",
            [
                "holding_id",
                "portfolio_reference",
                "instrument_isin",
                "quantity",
                "market_value",
                "currency",
                "run_date",
            ],
        )
        holding_index = 0
        for portfolio in self.portfolios:
            entity = self._entity(portfolio["id"])
            self._emit(
                portfolio_writer,
                portfolio["ref"],
                rows,
                {
                    "portfolio_id": f"PF{portfolio['index']:05d}",
                    "portfolio_reference": portfolio["ref"],
                    "client_reference": portfolio["ref"],
                    "mandate_type": entity.properties["mandate_type"],
                    "base_currency": entity.properties["base_currency"],
                    "market_value": entity.properties["market_value_asof"],
                    "advisor_employee_number": entity.properties["advisor_employee_number"],
                    "run_date": AS_OF.isoformat(),
                },
                {"market_value": "amount", "mandate_type": "text"},
            )
            for instrument_id in portfolio["holdings"]:
                holding_index += 1
                instrument = self._entity(instrument_id)
                holding_writer.write(
                    [
                        f"HL{holding_index:07d}",
                        portfolio["ref"],
                        instrument.properties["isin"],
                        round(rng.uniform(10, 90_000), 2),
                        round(rng.uniform(1_000, 9_000_000), 2),
                        instrument.properties["currency"],
                        AS_OF.isoformat(),
                    ]
                )
        note_writer = self._writer(
            "source_pwm",
            "pwm_advisor_note",
            [
                "note_id",
                "portfolio_reference",
                "written_on",
                "note_text",
                "document_key",
                "run_date",
            ],
        )
        self._advisor_writer = note_writer

    # -- 19. the stale warehouse mart --------------------------------------------------------------

    def _source_dwh(self) -> None:
        """A nightly extract that was correct at its own run_date and is now out of step.

        This is the richest source of plausible-but-wrong conflict in the dataset, and every bank
        has one.
        """

        from .bank import FORMATS

        fmt = FORMATS["source_dwh"]
        rng = self.streams.get("source:dwh")
        extract_date = date(2026, 2, 14)  # deliberately months behind the as-of date
        customer_writer = self._writer(
            "source_dwh",
            "dwh_customer_360",
            [
                "customer_key",
                "source_crm_id",
                "source_core_id",
                "customer_name",
                "country",
                "segment",
                "total_relationship_balance",
                "product_count",
                "primary_branch_code",
                "extract_run_date",
                "run_date",
            ],
        )
        parties = self.parties
        rows = len(parties)
        for party in parties:
            # The mart is an incomplete, stale extract: it never caught up with roughly a third
            # of the book. Covering every party would hand both approaches a ready-made join key
            # across CRM and core banking and remove the entity-resolution problem entirely.
            if rng.random() < 0.28:
                continue
            entity = self._entity(party["id"])
            record_id = self.dwh_key(party)
            # ... and where it does carry a mapping, some of them point at the wrong party
            crm_link = self.crm_id(party)
            core_link = self.core_id(party)
            if rng.random() < 0.06:
                wrong = rng.choice(parties)
                crm_link = self.crm_id(wrong)
            # the mart's own view of the name and segment, frozen at extract time
            name = party["name"].upper()
            if rng.random() < 0.25:
                name = self.noise.name_variant(rng, party["name"]).upper()
            self._emit(
                customer_writer,
                record_id,
                rows,
                {
                    "customer_key": record_id,
                    "source_crm_id": crm_link,
                    "source_core_id": core_link,
                    "customer_name": name,
                    "country": party.get("country"),
                    "segment": entity.properties.get("segment", "corporate"),
                    "total_relationship_balance": round(rng.uniform(0, 42_000_000), 2),
                    "product_count": rng.randrange(1, 9),
                    "primary_branch_code": entity.properties.get("primary_branch_code"),
                    "extract_run_date": fmt.format_date(extract_date),
                    "run_date": extract_date.isoformat(),
                },
                {
                    "customer_name": "name",
                    "segment": "text",
                    "total_relationship_balance": "amount",
                    "country": "text",
                },
            )
        summary_writer = self._writer(
            "source_dwh",
            "dwh_exposure_summary",
            [
                "summary_id",
                "customer_key",
                "obligor_id",
                "total_exposure",
                "total_rwa",
                "worst_grade",
                "extract_run_date",
                "run_date",
            ],
        )
        for index, party in enumerate(parties, start=1):
            summary_writer.write(
                [
                    f"DS{index:07d}",
                    self.dwh_key(party),
                    self.obligor_id(party),
                    round(rng.uniform(0, 120_000_000), 2),
                    round(rng.uniform(0, 90_000_000), 2),
                    rng.choice(("A", "BBB", "BB", "B")),
                    fmt.format_date(extract_date),
                    extract_date.isoformat(),
                ]
            )

    # -- junk rows ---------------------------------------------------------------------------------

    def _junk_rows(self, writer, table_rows: int, builder) -> None:
        """Defect 6: test rows and migration junk left behind in the table."""

        count = self.noise.junk_row_count(writer.table, table_rows)
        for index in range(1, count + 1):
            row = builder(index)
            row.setdefault("run_date", "1900-01-01")
            values = []
            for column in writer.columns:
                if column in row:
                    values.append(row[column])
                elif "name" in column:
                    values.append(self.noise.junk_name(writer.table))
                elif "date" in column or column.endswith("_on"):
                    values.append("1900-01-01")
                else:
                    values.append("")
            writer.write(values)
