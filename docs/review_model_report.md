# Fake review text model report

This is a small, synthetic demonstration dataset of fictional English and Manglish home-service reviews. It is not representative production data and the metrics are not evidence of real-world accuracy.

- Dataset rows: 840 (420 genuine, 420 fake)
- Languages: English 420; Manglish 420
- Source values: synthetic; near-duplicate groups: 649
- Grouped holdout: 652 train / 188 test; 40 hard challenge examples reserved for test; no near-duplicate group crosses the split
- Classifier: word unigram/bigram TF-IDF + LogisticRegression; split happens before vocabulary fitting

## Five-fold grouped cross-validation (training split)

| Metric | Mean | Standard deviation |
|---|---:|---:|
| Accuracy | 0.9818 | 0.0061 |
| Precision | 0.9852 | 0.0101 |
| Recall | 0.9787 | 0.0062 |
| F1 | 0.9819 | 0.0052 |

## Held-out test metrics

| Metric | Score |
|---|---:|
| Accuracy | 0.8777 |
| Precision | 0.9722 |
| Recall | 0.7692 |
| F1 | 0.8589 |

## Test confusion matrix

Rows are actual `[genuine, fake]`; columns are predicted `[genuine, fake]`.

```text
[[95  2]
 [21 70]]
```

## Ten example test errors

Text is shortened to 220 characters. These are held-out rows the classifier mislabelled.

| Actual | Predicted | Fake probability | Example |
|---|---|---:|---|
| fake | genuine | 0.286 | The technician called before arriving. He gave a clear quote, fixed the issue, and left the kitchen as he found it. |
| fake | genuine | 0.344 | I booked a visit for a tap that was dripping. It is not dripping now, and the final amount was what we discussed. |
| fake | genuine | 0.384 | The provider explained the options, completed the repair, and sent the receipt afterwards. I would call again. |
| fake | genuine | 0.330 | Work was finished in about an hour. The technician was polite and showed me the old part before replacing it. |
| fake | genuine | 0.219 | It took two visits to sort out the leak, but they came back and did not ask for another call-out fee. |
| fake | genuine | 0.348 | Booked online, got a reminder, and the provider arrived within the time window. Nothing more to add. |
| fake | genuine | 0.314 | The service was good. I had one question about the bill and got a useful answer later that evening. |
| fake | genuine | 0.276 | The cleaning was okay, with a few corners missed. They returned when I mentioned it and corrected those areas. |
| fake | genuine | 0.296 | The estimate was lower than another quote. The job took longer than expected but seems to be holding. |
| fake | genuine | 0.277 | We had a normal service visit. The provider was careful with the floor and tested the switch before leaving. |

The rules add independent risk signals at review time. Administrators make moderation decisions; the system never deletes reviews automatically.
