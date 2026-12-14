"""KPIs of the automated intake workflow on the synthetic batch (task 5.3, ADR 0021).

Two kinds of number, kept apart:

- Pass rate, recall, false positives and the modelled human minutes come from running the
  validation engine directly on the regenerated batch. They are the same on every run, and
  a test compares the committed files with a fresh run.
- Processing time is measured through the running API and its database (`timing`). It
  depends on the machine, so it is a recorded measurement and is not compared byte for byte.

Every comparison is with the *simulated* baseline of task 5.2, which is a model and not a
measurement. See docs/evaluation/kpis.md.
"""
