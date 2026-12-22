"""Prepared answers of the language model, used by the refinement tests."""

from dataguard.domain.ontology_change import Proposal

GIFT_CARD_QUESTION = "Which orders were paid by a gift card?"

GIFT_CARD_TURTLE = """
dg:GiftCardPayment a owl:Class ;
    rdfs:label "gift card payment"@en ;
    rdfs:comment "A payment made with a gift card. Gap: schema.org has no class for it."@en ;
    rdfs:subClassOf schema:PaymentMethod .
"""
GIFT_CARD_QUERY = """
PREFIX dg: <https://github.com/Yasindu01/dataguard/ontology#>
PREFIX schema: <https://schema.org/>
SELECT ?order WHERE { ?order a schema:Order ; schema:paymentMethod ?method .
                      ?method a dg:GiftCardPayment . }
"""
GIFT_CARD_POSITIVE = """
ex:o1 a schema:Order ; schema:paymentMethod ex:card1 .
ex:card1 a dg:GiftCardPayment .
"""
GIFT_CARD_NEGATIVE = """
ex:o2 a schema:Order ; schema:paymentMethod ex:visa .
ex:visa a schema:PaymentMethod .
"""


def proposal(
    turtle: str = GIFT_CARD_TURTLE,
    sparql: str = GIFT_CARD_QUERY,
    positive: str = GIFT_CARD_POSITIVE,
    negative: str = GIFT_CARD_NEGATIVE,
    rationale: str = "Gift card payments need their own class.",
) -> Proposal:
    return Proposal(turtle, sparql, positive, negative, rationale)


def answer(**parts: str) -> dict[str, str]:
    """The same proposal as the JSON answer of the model."""
    value = proposal(**parts)
    return {
        "turtle": value.turtle,
        "sparql": value.sparql,
        "positive_example": value.positive_example,
        "negative_example": value.negative_example,
        "rationale": value.rationale,
    }


VALID = proposal()

# A missing full stop between two statements.
MALFORMED = proposal(turtle=GIFT_CARD_TURTLE.replace("rdfs:label", "rdfs:label rdfs:label", 1))

# A payment method that is also a person: the classes are disjoint, so it can have no individual.
INCONSISTENT = proposal(
    turtle=GIFT_CARD_TURTLE.replace(
        "schema:PaymentMethod .", "schema:PaymentMethod, schema:Person ."
    )
)

REDEFINES_SCHEMA = proposal(
    turtle=GIFT_CARD_TURTLE + "\nschema:paymentMethod rdfs:range xsd:string .\n"
)

# "delivered date" already exists as the label of dg:deliveredDate.
DUPLICATE_TURTLE = """
dg:deliveryDate a owl:DatatypeProperty ;
    rdfs:label "delivery dates"@en ;
    rdfs:comment "When the parcel arrived. Gap: none found."@en ;
    rdfs:domain schema:ParcelDelivery ;
    rdfs:range xsd:dateTime .
"""
DUPLICATE_QUERY = """
PREFIX dg: <https://github.com/Yasindu01/dataguard/ontology#>
SELECT ?d WHERE { ?d dg:deliveryDate ?date . }
"""
NEAR_DUPLICATE = proposal(
    turtle=DUPLICATE_TURTLE,
    sparql=DUPLICATE_QUERY,
    positive='ex:d1 dg:deliveryDate "2025-01-01T00:00:00"^^xsd:dateTime .',
    negative="ex:d2 a schema:ParcelDelivery .",
)

COUPON_TURTLE = """
dg:couponCode a owl:DatatypeProperty ;
    rdfs:label "coupon code"@en ;
    rdfs:comment "The coupon used for an order. Gap: schema.org has no coupon on Order."@en ;
    rdfs:domain schema:Order ;
    rdfs:range xsd:string .
"""
COUPON = proposal(
    turtle=COUPON_TURTLE,
    sparql="""
PREFIX dg: <https://github.com/Yasindu01/dataguard/ontology#>
SELECT ?order WHERE { ?order dg:couponCode ?code . }
""",
    positive='ex:o1 a schema:Order ; dg:couponCode "SPRING" .',
    negative="ex:o2 a schema:Order .",
)

CONSTRAINT_TURTLE = (
    COUPON_TURTLE
    + """
dg:C13 a dg:QualityConstraint, owl:NamedIndividual ;
    rdfs:label "C13: coupon code pattern"@en ;
    rdfs:comment "A coupon code has upper-case letters and digits only."@en ;
    dg:onClass schema:Order ;
    dg:onProperty dg:couponCode ;
    dg:constraintType dg:Pattern ;
    dg:value "^[A-Z0-9]+$" ;
    dg:severity dg:Warning ;
    dg:measuresDimension dg:Consistency .
"""
)
WITH_CONSTRAINT = proposal(
    turtle=CONSTRAINT_TURTLE,
    sparql=COUPON.sparql,
    positive=COUPON.positive_example,
    negative=COUPON.negative_example,
)

INCOMPLETE_CONSTRAINT = proposal(
    turtle=CONSTRAINT_TURTLE.replace("    dg:severity dg:Warning ;\n", ""),
    sparql=COUPON.sparql,
    positive=COUPON.positive_example,
    negative=COUPON.negative_example,
)
