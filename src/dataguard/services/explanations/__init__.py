"""Plain-language explanations whose every sentence is checked against the report.

facts → prompt → language model → grounding checks → (repair, at most N rounds) → explanation,
or the template when the model is not available or never passes the checks.
"""
