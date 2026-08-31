"""Bank documents and finalisation.

10% of the bank's evidence lives only in free text (decision D-09) — a guarantee mentioned in a
credit memo, a beneficial owner named in a KYC pack, a related party named in an advisor note.
Some of those documents are scanned, so reading them means reading OCR output.
"""

from __future__ import annotations

from .common import LatentRelationship, random_date


class BankDocumentsMixin:
    def _build_documents(self) -> None:
        from .bank import (
            ADVISOR_NOTE_TEMPLATES,
            CREDIT_MEMO_TEMPLATES,
            KYC_TEMPLATES,
        )

        rng = self.streams.get("documents:plan")
        index = 0

        def emit(
            kind: str,
            title: str,
            body: str,
            subject: str,
            evidence: list[str],
            scanned: bool,
            writer=None,
            reference: str = "",
        ) -> None:
            nonlocal index
            index += 1
            document = self.docs.add(
                f"bnk-doc-{index:05d}",
                kind,
                title,
                body,
                subject,
                scanned=scanned,
                evidence_for=evidence,
            )
            for target in evidence:
                if target == subject:
                    continue
                self.sealed.add(
                    LatentRelationship(
                        subject,
                        target,
                        f"named_together_in_{kind}",
                        [f"document:{document.object_key}"],
                        text_only=True,
                    )
                )
            if writer is not None:
                day = random_date(rng)
                writer.write(
                    [
                        document.document_id,
                        reference,
                        day.isoformat(),
                        document.excerpt,
                        document.object_key,
                        day.isoformat(),
                    ]
                )

        # --- KYC / onboarding packs: name the beneficial owner in prose ------------------------
        corporates = self.corporates
        for _ in range(self.n(320)):
            if not corporates:
                break
            corporate = rng.choice(corporates)
            owner = (
                next((item for item in self.retail if item["id"] == corporate["owner"]), None)
                if corporate.get("owner")
                else None
            )
            owner_name = owner["name"] if owner else rng.choice(self.retail)["name"]
            body = rng.choice(KYC_TEMPLATES).format(
                source=rng.choice(
                    (
                        "sale of a business",
                        "inheritance",
                        "employment income",
                        "property disposal",
                        "dividends",
                    )
                ),
                owner=owner_name,
                pct=rng.randrange(25, 100),
                when=random_date(rng).isoformat(),
            )
            # a KYC pack walks the whole ownership structure, not just one name
            structure = [item for item in (owner,) if item]
            structure += rng.sample(self.corporates, min(len(self.corporates), rng.randrange(1, 4)))
            if self.retail:
                structure += rng.sample(self.retail, min(len(self.retail), rng.randrange(0, 3)))
            evidence = [item["id"] for item in structure if item["id"] != corporate["id"]]
            body += (
                "\n\nAssociated parties reviewed in this pack: "
                + ", ".join(item["name"] for item in structure if item["id"] != corporate["id"])
                + "."
            )
            emit(
                "kyc_pack",
                f"KYC Pack {corporate['name']}",
                body,
                corporate["id"],
                evidence,
                rng.random() < 0.4,
            )

        # --- credit memos: name a guarantor and a related party --------------------------------
        for _ in range(self.n(260)):
            if not self.loans:
                break
            loan = rng.choice(self.loans)
            borrower = next((item for item in self.parties if item["id"] == loan["borrower"]), None)
            guarantor = rng.choice(self.corporates) if self.corporates else None
            related = rng.choice(self.corporates) if self.corporates else None
            collateral_name = (
                self._entity(loan["collateral"][0]).properties["property_reference"]
                if loan["collateral"]
                else "unsecured"
            )
            body = rng.choice(CREDIT_MEMO_TEMPLATES).format(
                owner=guarantor["name"] if guarantor else "the parent",
                asset=collateral_name,
                industry=borrower.get("industry", "commercial lending") if borrower else "lending",
                related=related["name"] if related else "another group entity",
                rating=rng.choice(("A", "BBB", "BB")),
                when=random_date(rng).isoformat(),
            )
            group = [item for item in (guarantor, related) if item]
            group += rng.sample(self.corporates, min(len(self.corporates), rng.randrange(1, 3)))
            if self.counterparties:
                group += rng.sample(
                    self.counterparties, min(len(self.counterparties), rng.randrange(0, 2))
                )
            evidence = [item["id"] for item in group]
            body += (
                "\n\nGroup exposure also covers: " + ", ".join(item["name"] for item in group) + "."
            )
            emit(
                "credit_memo",
                f"Credit Memo {loan['ref']}",
                body,
                loan["id"],
                evidence,
                False,
                getattr(self, "_memo_writer", None),
                loan["ref"],
            )
            if guarantor is not None:
                self.sealed.add(
                    LatentRelationship(
                        guarantor["id"],
                        loan["id"],
                        "guarantees",
                        ["credit memo text only"],
                        text_only=True,
                    )
                )

        # --- covenant addenda -------------------------------------------------------------------
        for _ in range(self.n(180)):
            if not self.loans:
                break
            loan = rng.choice(self.loans)
            body = (
                f"Addendum to facility {loan['ref']}.\n\n"
                f"The borrower shall maintain a net leverage ratio below "
                f"{rng.uniform(2.5, 5.5):.2f}x tested quarterly. "
                f"A cross-default clause applies to any facility of "
                f"{rng.choice(self.corporates)['name'] if self.corporates else 'the group'}.\n\n"
                f"Security remains a first ranking charge. Waiver granted "
                f"{random_date(rng).isoformat()} in respect of the "
                f"{rng.choice(('Q1', 'Q2', 'Q3', 'Q4'))} test."
            )
            emit(
                "covenant_addendum",
                f"Covenant Addendum {loan['ref']}",
                body,
                loan["id"],
                [],
                rng.random() < 0.5,
                getattr(self, "_covenant_writer", None),
                loan["ref"],
            )

        # --- advisor meeting notes ---------------------------------------------------------------
        for _ in range(self.n(250)):
            if not self.portfolios:
                break
            portfolio = rng.choice(self.portfolios)
            client = next((item for item in self.retail if item["id"] == portfolio["client"]), None)
            related = rng.choice(self.corporates) if self.corporates else None
            body = rng.choice(ADVISOR_NOTE_TEMPLATES).format(
                client=client["name"] if client else "the client",
                industry=rng.choice(
                    ("infrastructure", "technology", "healthcare", "energy transition")
                ),
                related=related["name"] if related else "a related entity",
                mandate=rng.choice(("discretionary", "advisory")),
            )
            circle = [item for item in (client, related) if item]
            circle += rng.sample(self.corporates, min(len(self.corporates), rng.randrange(1, 3)))
            evidence = [item["id"] for item in circle]
            body += (
                "\n\nRelated holdings discussed: "
                + ", ".join(item["name"] for item in circle)
                + "."
            )
            emit(
                "advisor_note",
                f"Advisor Note {portfolio['ref']}",
                body,
                portfolio["id"],
                evidence,
                False,
                getattr(self, "_advisor_writer", None),
                portfolio["ref"],
            )

        # --- OTC confirmations --------------------------------------------------------------------
        for _ in range(self.n(140)):
            if not self.derivatives:
                break
            contract = rng.choice(self.derivatives)
            counterparty = next(
                (item for item in self.counterparties if item["id"] == contract["counterparty"]),
                None,
            )
            body = (
                f"Trade confirmation {contract['ref']}.\n\n"
                f"Counterparty: {counterparty['name'] if counterparty else 'unknown'}. "
                f"Under the ISDA master agreement dated {random_date(rng).isoformat()}.\n\n"
                f"Please confirm the economic terms by return. Settlement instructions "
                f"unchanged from the previous trade."
            )
            emit(
                "otc_confirmation",
                f"Confirmation {contract['ref']}",
                body,
                contract["id"],
                [counterparty["id"]] if counterparty else [],
                rng.random() < 0.6,
                getattr(self, "_confirmation_writer", None),
                contract["ref"],
            )

        # --- property valuation reports -----------------------------------------------------------
        for _ in range(self.n(50)):
            if not self.properties:
                break
            item = rng.choice(self.properties)
            entity = self._entity(item["id"])
            body = (
                f"Valuation report for {entity.properties['property_reference']}, "
                f"{entity.properties['address_line']}, {entity.properties['city']}.\n\n"
                f"Market value assessed at "
                f"{entity.properties['valuation_amount']:,.0f} GBP as at "
                f"{entity.properties['valuation_date']}. Basis: market value with vacant "
                f"possession.\n\nThe property is subject to a charge in favour of the bank."
            )
            emit(
                "valuation_report",
                f"Valuation {entity.properties['property_reference']}",
                body,
                item["id"],
                [],
                True,
            )

        self.docs.write_index()

    # -- finalise ----------------------------------------------------------------------------------

    def _finalise(self) -> None:
        self._apply_recall_floor()
        for writer in self._writers:
            qualified, rows, checksum = writer.close()
            self.manifest.add_table(qualified, rows, checksum)
        counts = self.layer.write(self.root)
        for key, value in counts.items():
            self.manifest.add_count(key, value)
        self.manifest.add_count("documents", len(self.docs.documents))
        self.manifest.add_count("defects", self.ledger.write(self.root / "defects.jsonl"))
        by_relation = self.sealed.write(self.root)
        self.manifest.add_count("latent_relationships", len(self.sealed.relationships))
        self.manifest.add_count("relation_types", len(by_relation))
        self.manifest.write(self.root / "manifest.json")

    def _apply_recall_floor(self) -> None:
        """Mark at most 1% of latent relationships as having every trace destroyed."""

        rng = self.streams.get("recall_floor")
        total = len(self.sealed.relationships)
        budget = int(total * 0.01)
        for relationship in rng.sample(self.sealed.relationships, min(budget, total)):
            relationship.destroyed = True
