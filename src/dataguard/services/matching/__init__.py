"""Matching the columns of CSV files to ontology concepts.

The work is a pipeline (design pattern: Pipe and filter). Each module is one stage:

1. ``columns``: read the values of each column (the data that the next stages look at).
2. ``candidates``: neural stage. Embeddings and the LLM score every possible concept.
3. ``filters``: symbolic stage. The ontology removes candidates that cannot be right.
4. ``assignment``: the best combination of matches for the whole file, with the Hungarian
   algorithm, then a second check of the structural rules.
5. ``proposal``: the mapping (see ``domain/mapping.py``), with the reasons of every choice.

``service.MatchingService`` runs the stages in this order. The LLM only proposes: every
neural score passes through the symbolic filters before it can be chosen.
"""
