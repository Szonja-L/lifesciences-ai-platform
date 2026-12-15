"""The fixed protocol of the evaluation: names and numbers chosen before any result existed.

Constants only, so that the report and the command line can read them without importing
scikit-learn (ADR 0023).
"""

ARM_NAME = "tfidf-logreg"  # the baseline's name in every result file
N_SPLITS = 5  # folds per repeat; every class needs at least this many documents
N_REPEATS = 10  # repetitions of the stratified split
FOLD_SEED = 2026  # seed of the repeated split
