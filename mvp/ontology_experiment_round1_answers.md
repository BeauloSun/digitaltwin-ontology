# Round 1 — verbatim answers (archive)

Archived 2026-08-29 when `ontology_experiment_questions.md` was condensed into numbered decisions
(D-01 … D-19). This file preserves the original wording. Commit `afc54a9` holds the A1–B11 answers;
the C12–C16 answers were working-tree only and are preserved here.

---

**A1 — What are we measuring, and against what truth?**

> Due to relationships are complicated, and difficult for human reviews to happen before the data
> gets generated. Therefore I recommend both methods produce relationships and connect the result
> into the mvp UI for human review. There are two very obvious metrics can be gathered during the
> relationship producing stage
>
> 1. How much token costs are required to generate relationships for everything required during
>    'client onboarding' stage.
> 2. How much time it took to generate the entire client dataset relationship

**A2 — Is entity resolution in scope?**

> Go ahead with your recommendation, in scope for bank dataset, and cement. Make the data more
> random and around 5% broken (like contains null values, same entity has different names, same
> customer might have different 'ids' like beneficial_owner_id and customer_id, beneficiary_id etc.)

**A3 — Shared relationship taxonomy?**

> (shared taxonomy: yes)
>
> (does B run constrained or unconstrained: Definitely unconstrained to fully utilize the model's
> power)
>
> (how novel-but-valid B output is credited: Human manual verification, huamn will give scores by
> reviewing the final produced ontology and see which one semantically and logically produced a
> better digital twin of the client's company. In our experiment case for both a bank and a cement
> factory.)

**A4 — What layer do the approaches consume?**

> Think about this scenario, when client has onboarded their company data (for now let's assume all
> sql / csv - i.e. structured data) to our platform. So the data must already be having the correct
> intended, human reviewed schema, data source. So the current experiment is for the ontology system
> to start from already connected but not cleaned data. Then starting to build the entire graph map
> system, digital twin, ontology or whatever you want to call it. Relationship graphs from the point
> where both mechanism will have full access to the data. So exactly to your point, the purpose of
> this is to see which method builds a better connection graph.

**B5 — Scale targets**

> I would agree with you on both numbers.
>
> Connection doesn't necessarily need to have a deteremined count, but maximum no more than all
> nodes has a connection between each individual entities or nodes (but it's totally fine if any two
> nodes doesn't have a connection because it doesn't make sense to have a connection)

**B6 — Relationship granularity ceiling**

> Relationships stays entity level, agree.

**B7 — Structured vs unstructured mix**

> (unstructured share, bank: 10%) (cement: 40%)
>
> (where it lives: text properties / documents / If possible and easy to setup locally hosted Mongo
> DB connection and store data, you can implement that as well. Also check for minio, is it possible
> to make it looks like a locally hosted s3 bucket for object store?)

**B8 — Noise model**

> Adopted as drafted — see §3 of `ontology_experiment_questions.md` (unchanged).

**B9 — Language**

> Use Full english for both experimental cases.

**B10 — Bank domain coverage**

> (systems: Customer information, accounts, debit and credits, loans, CDS, market and stocks, OTC
> trading, derivatives, secured funding, MLO outflow, liquidity metrics, credit metrics,
> intercompany loans, deposits, HR, real estates, fx rates, private wealth management, etc..)
>
> (deliberate overlaps / shared-key policy: One customer might have multiple beneficial ids, some of
> the pwm entity might be masked due to data security - but we can worry about security later, just
> assume both methods has the same access across all data. FX rates should be different for each
> day, the same instrument might be listed on differnt stock exchanges so that they may have
> different identifiers and due to global time difference small amount of data might be empty - very
> small percentage), feel free to add more.

**B11 — Cement factory expansion**

> (new topics/sources to add: Cement truck scale, thermometer, more trucks, more workers, more
> furnaces, expand on the existing source. Client record, Raw material provider information,
> accounting record or profitability. Truck maintenance schedule, pending construction site or
> delivery schedules. Driver schedule and the driver's absense record etc...)
>
> (what mess to introduce: Latencies in GPS locations, so coordinates are not consistent. Sometimes
> simulate hardware break down, the weighing process of the cement might be inaccurate or the number
> might be missing, with a flag of human input)

**C12 — Where do experiment outputs go?**

> The output should be demonstrated by two different tabs in the sphere format in the mvp UI, so
> that human can review. The UI should also provide ability for human to directly judge on the UI
> which one is better. Also giving out reasons, and the human judgement result should be stored in a
> simple SQL database in the backend. Also both approaches should propose relationships with
> confidence, evidence and rationale, if it's using a deterministic algorithm, it should also
> deterministically output some logs during the calculation. Which it's up to the two teams
> implement the their respective method to determine what format they are going to output and where
> to store them.

**C13 — Bulk-load path**

> We prepare the data and do all the pre-requisits now, load everything in postgreSQL, doesn't have
> to go through HTTP API, can load in batches. I might not have fully understood this question, if my
> above answers are not sufficient enough for the decision making, just elaborate more on the
> rationale behind this question and I can provide more specific and accurate answers. But if you
> feel this is enough for implementation, go for it.

**C14 — Dataset isolation and distribution**

> Actually the data we have for today demo doesn't really need to be saved anywhere. If the newly
> generated data for both scenario is not going to use any part of the existing data, just delete the
> current data. Since in both experiment they are going to build new ontologies and set that to make
> the UI visualize correctly as part of the experiment. So simple ask - we are safe to delete all
> data that are not reused in this round of new data generation.

**C15 — Budget, models, fairness**

> Before both team implement their solution, they should have a yaml file or something similar to
> fill in the token unit cost for the model they are using, so that later on we can review and easier
> to see the cost comparison. The human cost doesn't count towards this experiment, we only focused
> on the API key costs (which the algorithmic option probably won't use that much but that's okay, we
> also want the quality of the ontology connections/relations)

**C16 — Who runs what, by when**

> This is not required for now, since this project doesn't have a tight timeline, people will do it
> whenever they have time. You just keep a very concise short summary of both options as their name,
> no real name ownership is needed.
