# Competency questions

A competency question is a question that the ontology must be able to answer. If the terms needed
to write the query do not exist, the ontology is incomplete. Each question has a SPARQL file in
[`cq/`](cq/) and is tested on a small graph with known answers
([`cq/test_graph.ttl`](cq/test_graph.ttl), answers in
[`cq/expected_answers.json`](cq/expected_answers.json)). The same suite is run again before any
ontology change is published or activated.

| ID | Question | What it needs from the ontology | Query |
|---|---|---|---|
| CQ1 | Which orders have no customer? | `schema:Order`, `schema:customer` | [cq1.rq](cq/cq1.rq) |
| CQ2 | Which order items have a non-positive unit price? | `schema:OrderItem`, `dg:unitPrice` | [cq2.rq](cq/cq2.rq) |
| CQ3 | Which deliveries were delivered before the order was placed? | `schema:orderDelivery`, `schema:orderDate`, `dg:deliveredDate` | [cq3.rq](cq/cq3.rq) |
| CQ4 | Which order items are returns? | `dg:ReturnItem`, `dg:isReturn` | [cq4.rq](cq/cq4.rq) |
| CQ5 | Which constraints measure the Consistency dimension? | `dg:QualityConstraint`, `dg:measuresDimension` | [cq5.rq](cq/cq5.rq) |
| CQ6 | Which constraints are required by the RevenueReporting profile? | `dg:FitnessProfile`, `dg:requiresConstraint` | [cq6.rq](cq/cq6.rq) |

CQ1–CQ4 ask about the data. CQ5 and CQ6 ask about the constraints themselves, which is possible
because constraints are stored in the ontology and not in the code.
