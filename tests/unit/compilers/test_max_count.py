from tests.unit.compilers.helpers import broken_by, turtle


def test_one_customer_is_allowed_and_two_are_reported(ontology_service):
    data = """
    ex:one a schema:Order ; schema:customer ex:alice .
    ex:two a schema:Order ; schema:customer ex:alice, ex:bob .
    """

    assert broken_by(ontology_service.graph, "C2", data) == ["two"]


def test_every_order_with_a_shared_number_is_reported(ontology_service):
    data = """
    ex:a a schema:Order ; schema:orderNumber "1" .
    ex:b a dg:CancelledOrder ; schema:orderNumber "1" .
    ex:c a schema:Order ; schema:orderNumber "2" .
    ex:d a schema:Order .
    """

    assert broken_by(ontology_service.graph, "C8", data) == ["a", "b"]


def test_same_number_on_another_class_does_not_count(ontology_service):
    data = """
    ex:order a schema:Order ; schema:orderNumber "1" .
    ex:other a schema:Product ; schema:orderNumber "1" .
    """

    assert broken_by(ontology_service.graph, "C8", data) == []


def test_limit_per_value_can_be_higher_than_one(ontology_service):
    ontology = ontology_service.graph + turtle("""
    dg:C90 a dg:QualityConstraint ; rdfs:comment "A name is used at most twice." ;
        dg:onClass schema:Product ; dg:onProperty schema:name ; dg:perValue true ;
        dg:constraintType dg:MaxCount ; dg:value 2 ;
        dg:severity dg:Warning ; dg:measuresDimension dg:Uniqueness .
    """)
    data = """
    ex:a a schema:Product ; schema:name "twice" .
    ex:b a schema:Product ; schema:name "twice" .
    ex:c a schema:Product ; schema:name "three times" .
    ex:d a schema:Product ; schema:name "three times" .
    ex:e a schema:Product ; schema:name "three times" .
    """

    assert broken_by(ontology, "C90", data) == ["c", "d", "e"]
