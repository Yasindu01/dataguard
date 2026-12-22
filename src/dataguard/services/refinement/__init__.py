"""The ontology refinement loop.

Design pattern: Pipe and filter. A request goes through these stages, one module each:

    context (nearby ontology terms) → prompt (neural proposal) → checks (symbolic, Strategy)
    → loop (repair rounds) → publishing (a new ontology version, after a curator's approval)

The language model only proposes. The checks and the curator decide.
"""
