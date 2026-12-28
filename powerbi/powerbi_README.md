# Learn Power BI with the credit risk project (on a Mac)

You will build a four-page report from this project, entirely in the browser. Each part teaches
one core Power BI skill, and your validation report tells you whether the numbers are right.

| Part | You build | You learn |
|---|---|---|
| 1 | Data files and an account | Setup |
| 2 | Clean, typed tables | Power Query |
| 3 | A star schema | Data modelling |
| 4 | About 15 measures | DAX |
| 5 | Four report pages | Report design |

Menu names can move slightly between Power BI updates.

---

## Part 1. Setup

### 1.1 Export the data
Put `export_for_powerbi.py` in a new `powerbi` folder in this repository. Start PostgreSQL, use the
Python environment you ran the notebooks in, and run this from the repository folder:

```bash
python powerbi/export_for_powerbi.py
```

It reads your two clean views, refits the models as in the notebooks, and writes seven CSV files to
`powerbi/data/`. At the end it prints its results next to your report's. A last-digit difference in
the models can come from a different library version. Anything larger means the data or views differ.

The files hold customer-level Kaggle data, so the script also adds a `.gitignore` that keeps them out
of GitHub.

*Why files and not a direct PostgreSQL connection?* The database is on your Mac, and Power BI in the
browser cannot reach it without a gateway program that runs on Windows.

### 1.2 Get an account
Power BI needs a work or school email. Gmail, Outlook.com and similar are refused.

1. **Try a work or university email first** at app.powerbi.com. Choose the free licence. Some
   organisations block sign-up. If you use a work account, check that your employer is fine with
   personal projects there.
2. **Otherwise start a Microsoft 365 business trial.** It gives you a
   `you@yourname.onmicrosoft.com` work account, which you then use for Power BI. Read the billing
   terms at sign-up and set a reminder to cancel, because trials can turn into paid plans.

You also need OneDrive for work or school on that account, because Power BI stores uploaded files
there. Check by opening OneDrive from office.com.

The free licence lets you build in **My workspace** for your own use. Sharing live reports needs Pro.

---

## Part 2. Load and clean (Power Query)

1. In app.powerbi.com choose **Create > Get data > Text/CSV**.
2. Choose **Upload file** and pick `customers.csv`. If asked, set the authentication kind to
   **Organizational account** and sign in. Continue to the Power Query editor.
3. **Set the locale before anything else:** Options > Project options > Locale > **English (United
   States)**. The files use a decimal point. Under a locale that uses a decimal comma, such as
   Georgian, 0.05 can be misread. If types were already detected, delete the *Changed type* step and
   detect them again.
4. Use **Get data** in the editor to add the other six files. If the first row was not used as
   headers, choose **Use first row as headers**.
5. Rename the queries to match the file names: `customers`, `age_bands`, `late_bands`,
   `income_bands`, `score_bands`, `model_performance`, `model_drivers`.
6. Check the types in `customers`:
   - Text: `customer_key`, `sample`
   - Decimal number: `monthly_income`, `revolving_utilization`, `scorecard_pd`, `challenger_pd`
   - Whole number: everything else
7. Add your first transformation. In `customers`, choose **Add column > Custom column**, name it
   `outcome`, set its type to Text and enter:

```
if [defaulted] = null then "Unknown" else if [defaulted] = 1 then "Defaulted" else "Repaid"
```

8. Click through **Applied steps** on the right. Each step is a recorded transformation, like the
   steps of your SQL view, and is replayed at every refresh.
9. Next to the final button, choose **Create a semantic model only**, name it `Credit risk` and save
   it to **My workspace**.

---

## Part 3. Model the data (star schema)

`customers` is the **fact table**: one row per customer. The four `_bands` tables are **dimensions**:
short lists that you filter and group by.

1. Open the model and switch from **Viewing** to **Editing**. Changes save automatically and there is
   no undo.
2. Drag each ID from the dimension to the same column in `customers`:

| From (one) | To (many) |
|---|---|
| `age_bands[age_band_id]` | `customers[age_band_id]` |
| `late_bands[late_band_id]` | `customers[late_band_id]` |
| `income_bands[income_band_id]` | `customers[income_band_id]` |
| `score_bands[score_band_id]` | `customers[score_band_id]` |

   Each should be **one-to-many**, **single** direction and **active**. Delete any other relationships
   Power BI created. `model_performance` and `model_drivers` stay unconnected, because they describe
   models, not customers.

3. Fix the sort order, otherwise D10 comes before D2. Select the column, then **Sort by column**:
   - `income_bands[income_band]` by `income_band_id`
   - `late_bands[late_band]` by `late_band_id`
   - `age_bands[age_band]` by `age_band_id`
   - `model_performance[model]` by `model_order`
4. Hide all the `_id` columns in `customers`, so that you always group by the dimensions.

---

## Part 4. Measures (DAX)

A **measure** is calculated again for every bar, row and card, using only the customers that are
currently filtered. This is called **filter context**, and it is the most important idea in Power BI.
In SQL you wrote one `GROUP BY` per segment. Here one measure works for all of them.

Select `customers`, choose **New measure**, and add these one at a time. Type them rather than
pasting. After each one, set the format (percentage, whole number or decimal).

### Level 1: basic aggregation

```dax
Customers = COUNTROWS ( customers )
```
```dax
Defaults = SUM ( customers[defaulted] )
```
```dax
Default Rate = DIVIDE ( [Defaults], COUNT ( customers[defaulted] ) )
```
```dax
Avg Scorecard PD = AVERAGE ( customers[scorecard_pd] )
```
```dax
Avg Challenger PD = AVERAGE ( customers[challenger_pd] )
```

`COUNT` skips blanks, so the 101,503 new applicants with no known outcome do not lower the rate.
`DIVIDE` returns blank instead of an error when it divides by zero.

### Level 2: changing the filter context with CALCULATE

```dax
Overall Default Rate = CALCULATE ( [Default Rate], REMOVEFILTERS () )
```
```dax
Risk vs Average = DIVIDE ( [Default Rate], [Overall Default Rate] )
```

`REMOVEFILTERS` ignores the current bar or row, so you can compare a segment with the whole
portfolio. A value of 5 means five times the average risk.

### Level 3: model performance

```dax
Train AUC = CALCULATE ( MAX ( model_performance[auc] ), model_performance[sample] = "Train" )
```
```dax
Test AUC = CALCULATE ( MAX ( model_performance[auc] ), model_performance[sample] = "Test" )
```
```dax
Test Gini = 2 * [Test AUC] - 1
```
```dax
Overfitting Gap = [Train AUC] - [Test AUC]
```

### Level 4: rebuild your PSI function

```dax
Train Share =
DIVIDE (
    CALCULATE ( [Customers], customers[sample] = "Train" ),
    CALCULATE ( [Customers], customers[sample] = "Train", REMOVEFILTERS ( score_bands ) )
)
```
```dax
New Share =
DIVIDE (
    CALCULATE ( [Customers], customers[sample] = "New" ),
    CALCULATE ( [Customers], customers[sample] = "New", REMOVEFILTERS ( score_bands ) )
)
```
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

`SUMX` goes through the score bands one by one and adds up the results, like `np.sum` in notebook 06.

```dax
PSI Status =
SWITCH (
    TRUE (),
    ISBLANK ( [PSI] ), BLANK (),
    [PSI] < 0.10, "Stable",
    [PSI] <= 0.25, "Moderate shift",
    "Significant shift"
)
```

---

## Part 5. Build the report

From the model, create a new report. Save it to My workspace and add four pages.

**Page 1. Portfolio overview**
- Page filter: `customers[sample]` is Train or Test
- Cards: Customers, Defaults, Default Rate, Avg Scorecard PD
- Column chart: `age_band` by Default Rate, with Customers in the tooltip
- Slicer: `income_band`

**Page 2. Risk segments**
- Same page filter as page 1
- Bar chart: `late_band` by Default Rate
- Column chart: `income_band` by Default Rate
- Table: `late_band`, Customers, Default Rate, Risk vs Average

Click a bar and watch the other visuals respond. That is filter context in action.

**Page 3. Model comparison**
- Table: `model`, Train AUC, Test AUC, Test Gini, Overfitting Gap (turn totals off)
- Line chart: `score_band` with Default Rate, Avg Scorecard PD and Avg Challenger PD. Filter this
  visual to Test. The closer the lines, the better the predicted risk matches real defaults.
- Bar chart: `feature` by `challenger_mean_abs_shap`

**Page 4. Stability**
- Cards: PSI (4 decimals) and PSI Status
- Clustered column chart: `score_band` with Train Share and New Share
- Text box with your own caveat: both files come from the same period, so this does not test
  stability over time

### Check your work against your report

| Where | Filter | Should show |
|---|---|---|
| Customers | none | 251,502 |
| Customers | Train and Test | 149,999 |
| Defaults | none | 10,026 |
| Default Rate | none | 6.68% |
| Default Rate | age band 20s | 11.73% |
| Default Rate | 1 time late | 33.66% |
| Default Rate | code 96/98 | 54.65% |
| Default Rate | income missing | 5.61% |
| Default Rate | income D2 | about 9.68% |
| Test Gini | Logistic regression | 0.707 |
| Test Gini | LightGBM v2 | 0.731 |
| PSI | none | 0.0001 |

If one is wrong, check in this order: the relationship, the page filter, the column type and locale,
then the formula.

---

## Practise without instructions

1. Write `Missing Income Share`: the share of customers with `missing_income` = 1. It should show
   19.82% for Train and Test.
2. Write `High Utilization Default Rate` using `CALCULATE`. It should show 39.8%.
3. The 100+ age band shows 7.69% from only 13 customers. Write a version of Default Rate that is blank
   when there are fewer than 100 customers.
4. Add a slicer that switches one chart between scorecard and challenger PD (search for "field
   parameters").

## Put it in your portfolio

Add screenshots of the four pages to this folder and show them in the main README. Do not publish the
CSV files or a downloaded report file, because both contain the Kaggle data.

## When you need Windows

Power BI Desktop is Windows only, and many job descriptions expect it. The modelling, DAX and design
skills here carry over. When you want Desktop itself, run Windows 11 on your Mac in a virtual machine
such as Parallels (paid), or borrow a Windows PC.
