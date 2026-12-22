from dataguard.services.matching.assignment import Option, assign


def chosen(result):
    return {row: (option.choice if option else None) for row, option in result.chosen.items()}


def test_global_best_beats_greedy_choice():
    # Greedy would give "date" to column 0 (0.6) and leave column 1 with nothing good.
    options = [
        Option(0, "date", 0.6, "date"),
        Option(0, "number", 0.5, "number"),
        Option(1, "date", 0.9, "date"),
    ]

    result = assign(2, options, min_score=0.1)

    assert chosen(result) == {0: "number", 1: "date"}
    assert result.total == 1.4


def test_a_slot_is_given_to_one_column_only():
    options = [Option(0, "date", 0.8, "date"), Option(1, "date", 0.7, "date")]

    assert chosen(assign(2, options, min_score=0.1)) == {0: "date", 1: None}


def test_options_with_their_own_slots_can_share_a_concept():
    options = [Option(0, ("id", 0), 0.8, "id"), Option(1, ("id", 1), 0.7, "id")]

    assert chosen(assign(2, options, min_score=0.1)) == {0: "id", 1: "id"}


def test_a_low_score_is_never_chosen():
    result = assign(1, [Option(0, "x", 0.05, "x")], min_score=0.1)

    assert chosen(result) == {0: None}
    assert result.total == 0.0
