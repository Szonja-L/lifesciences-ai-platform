### Headline

| Arm | Condition | Scope | Correct | Accuracy (95% Wilson interval) | Macro F1 | unclear | no answer |
|---|---|---|---|---|---|---|---|
| tfidf-logreg | as_selected | repeat 0 of 10 (out-of-fold) | 41/45 | 0.911 (0.793 to 0.965) | 0.910 | 0 | 0 |
| tfidf-logreg | masked | repeat 0 of 10 (out-of-fold) | 35/45 | 0.778 (0.637 to 0.875) | 0.772 | 0 | 0 |
| claude-haiku-5-5 | as_selected | single run | 45/45 | 1.000 (0.921 to 1.000) | 1.000 | 0 | 0 |
| claude-haiku-5-5 | masked | single run | 38/45 | 0.844 (0.712 to 0.923) | 0.902 | 6 | 0 |

### Baseline spread over repeats (mean, with minimum to maximum)

| Condition | Repeats | Accuracy | Macro F1 | Brier (top label) | ECE (5 bins) |
|---|---|---|---|---|---|
| as_selected | 10 | 0.931 (0.889 to 0.956) | 0.930 (0.887 to 0.955) | 0.181 (0.179 to 0.185) | 0.352 (0.307 to 0.379) |
| masked | 10 | 0.773 (0.689 to 0.844) | 0.770 (0.688 to 0.843) | 0.218 (0.216 to 0.222) | 0.222 (0.134 to 0.295) |

### Confusion matrix: tfidf-logreg, as_selected

|  | predicted photosynthesis | predicted plant-genomics | predicted unclear | predicted no answer |
|---|---|---|---|---|
| true photosynthesis | 23 | 0 | 0 | 0 |
| true plant-genomics | 4 | 18 | 0 | 0 |

### Confusion matrix: tfidf-logreg, masked

|  | predicted photosynthesis | predicted plant-genomics | predicted unclear | predicted no answer |
|---|---|---|---|---|
| true photosynthesis | 21 | 2 | 0 | 0 |
| true plant-genomics | 8 | 14 | 0 | 0 |

### Confusion matrix: claude-haiku-5-5, as_selected

|  | predicted photosynthesis | predicted plant-genomics | predicted unclear | predicted no answer |
|---|---|---|---|---|
| true photosynthesis | 23 | 0 | 0 | 0 |
| true plant-genomics | 0 | 22 | 0 | 0 |

### Confusion matrix: claude-haiku-5-5, masked

|  | predicted photosynthesis | predicted plant-genomics | predicted unclear | predicted no answer |
|---|---|---|---|---|
| true photosynthesis | 17 | 1 | 5 | 0 |
| true plant-genomics | 0 | 21 | 1 | 0 |

### Calibration: tfidf-logreg, as_selected

| Stated confidence | Answers | Mean confidence | Accuracy |
|---|---|---|---|
| 0.0 to 0.2 | 0 |  |  |
| 0.2 to 0.4 | 0 |  |  |
| 0.4 to 0.6 | 33 | 0.560 | 0.879 |
| 0.6 to 0.8 | 12 | 0.640 | 1.000 |
| 0.8 to 1.0 | 0 |  |  |

### Calibration: tfidf-logreg, masked

| Stated confidence | Answers | Mean confidence | Accuracy |
|---|---|---|---|
| 0.0 to 0.2 | 0 |  |  |
| 0.2 to 0.4 | 0 |  |  |
| 0.4 to 0.6 | 38 | 0.541 | 0.763 |
| 0.6 to 0.8 | 7 | 0.617 | 0.857 |
| 0.8 to 1.0 | 0 |  |  |

### Calibration: claude-haiku-5-5, as_selected

| Stated confidence | Answers | Mean confidence | Accuracy |
|---|---|---|---|
| 0.0 to 0.2 | 0 |  |  |
| 0.2 to 0.4 | 0 |  |  |
| 0.4 to 0.6 | 0 |  |  |
| 0.6 to 0.8 | 2 (few) | 0.660 | 1.000 |
| 0.8 to 1.0 | 43 | 0.905 | 1.000 |

### Calibration: claude-haiku-5-5, masked

| Stated confidence | Answers | Mean confidence | Accuracy |
|---|---|---|---|
| 0.0 to 0.2 | 0 |  |  |
| 0.2 to 0.4 | 0 |  |  |
| 0.4 to 0.6 | 0 |  |  |
| 0.6 to 0.8 | 8 | 0.652 | 0.875 |
| 0.8 to 1.0 | 31 | 0.887 | 1.000 |

### Who is right where (baseline repeat 0 against each LLM)

| Condition | LLM | Both right | Only tfidf-logreg right | Only LLM right | Neither |
|---|---|---|---|---|---|
| as_selected | claude-haiku-5-5 | 41 | 0 | 4 | 0 |
| masked | claude-haiku-5-5 | 29 | 6 | 9 | 1 |
