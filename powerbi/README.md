# Power BI report

A four-page interactive report on the credit risk project, built in the Power BI service
from the cleaned PostgreSQL views and the fitted models.

## 1. Portfolio overview
Default rate falls with age, from 11.7% for customers in their 20s to 1.9% in their 90s.

![Portfolio overview](images/overview.png)

## 2. Risk segments
Customers with one payment 90+ days late default at 33.7%, compared with 4.6% for those with none.

![Risk segments](images/segments.png)

## 3. Model comparison
LightGBM v2 ranks customers slightly better than the scorecard (test Gini 0.731 vs 0.707).
Both models slightly underestimate the riskiest group.

![Model comparison](images/models.png)

## 4. Population stability
The score is stable between the training customers and the Kaggle test file (PSI 0.0001).
Both files cover the same period, so this does not test stability over time.

![Population stability](images/stability.png)

## How it was built
- **Data:** `export_for_powerbi.py` reads the two cleaned views, refits the models and writes seven tables.
- **Model:** a star schema with one customer table (251,502 rows) and four lookup tables for
  age, late payments, income and score bands.
- **Measures:** default rate, risk compared with the average, AUC, Gini, overfitting gap and PSI, written in DAX.

The PSI measure goes through the ten score bands and adds up their contributions:

```dax
PSI =
SUMX (
    VALUES ( score_bands[score_band] ),
    VAR t = [Train Share]
    VAR n = [New Share]
    RETURN
        IF ( t > 0 && n > 0, ( n - t ) * LN ( n / t ) )
)
```

## Data
The exported tables contain customer-level Kaggle data, so they are not included here.
