import getpass
import os
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy import URL, create_engine

OUT = Path(__file__).resolve().parent / "data"


# ---------------------------------------------------------------- 1. Read
password = os.environ.get("PGPASSWORD") or getpass.getpass("Postgres password: ")
engine = create_engine(URL.create(
    "postgresql+psycopg2", username="postgres", password=password,
    host="localhost", port=5432, database="credit"))

known = pd.read_sql("SELECT * FROM credit_clean ORDER BY customer_id", engine)
new = pd.read_sql("SELECT * FROM credit_test_clean ORDER BY customer_id", engine)
print(f"Read {len(known):,} training-file and {len(new):,} new customers")


# ---------------------------------------------------------------- 2. Prepare (as in notebook 06)
debt_median = known["debt_ratio"].median()


def prepare(df):
    df = df.copy()
    for col in ["late_30_59", "late_60_89", "late_90"]:
        df[col] = df[col].fillna(0)
    df["debt_ratio_missing"] = df["debt_ratio"].isna().astype(int)
    df["debt_ratio"] = df["debt_ratio"].fillna(debt_median)
    df["revolving_utilization"] = df["revolving_utilization"].clip(upper=1)
    return df


known_p, new_p = prepare(known), prepare(new)
y = known_p["serious_delinquency"]
X = known_p.drop(columns=["customer_id", "serious_delinquency"])
X_new = new_p[X.columns]
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.3, stratify=y, random_state=42)


# ---------------------------------------------------------------- 3. Models
print("Fitting the models...")
models = {
    "Logistic regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
    "LightGBM v1": lgb.LGBMClassifier(
        n_estimators=500, learning_rate=0.05, num_leaves=31, random_state=42, verbose=-1),
    "LightGBM v2": lgb.LGBMClassifier(
        n_estimators=300, learning_rate=0.05, num_leaves=15, min_child_samples=200,
        random_state=42, verbose=-1),
    "LightGBM v3": lgb.LGBMClassifier(
        n_estimators=500, learning_rate=0.01, num_leaves=31, random_state=42, verbose=-1),
}
performance = []
for order, (name, model) in enumerate(models.items(), start=1):
    model.fit(X_train, y_train)
    train_auc = roc_auc_score(y_train, model.predict_proba(X_train)[:, 1])
    test_auc = roc_auc_score(y_test, model.predict_proba(X_test)[:, 1])
    performance += [(name, order, "Train", train_auc), (name, order, "Test", test_auc)]
performance = pd.DataFrame(performance, columns=["model", "model_order", "sample", "auc"])

scorecard, challenger = models["Logistic regression"], models["LightGBM v2"]

# Mean absolute SHAP value per feature, same 5,000 customers as notebook 07.
# pred_contrib is LightGBM's built-in SHAP; the last column is the base value.
sample = X_test.sample(min(5000, len(X_test)), random_state=42)
shap_values = challenger.booster_.predict(sample, pred_contrib=True)[:, :-1]
drivers = pd.DataFrame({
    "feature": X.columns,
    "scorecard_coefficient": scorecard[-1].coef_[0],
    "scorecard_odds_ratio": np.exp(scorecard[-1].coef_[0]),
    "challenger_mean_abs_shap": np.abs(shap_values).mean(axis=0),
})


# ---------------------------------------------------------------- 4. Customer table
def ntile(values, n):
    """Same group sizes as SQL's NTILE."""
    size, extra = divmod(len(values), n)
    labels = np.repeat(np.arange(1, n + 1), [size + (i < extra) for i in range(n)])
    return pd.Series(labels, index=values.sort_values(kind="stable").index)


edges = np.unique(np.quantile(
    scorecard.predict_proba(X_train)[:, 1], np.linspace(0, 1, 11)))
edges[0], edges[-1] = -np.inf, np.inf


def customer_table(clean, features, prefix):
    out = pd.DataFrame({"customer_key": prefix + clean["customer_id"].astype(str)})
    out["defaulted"] = pd.to_numeric(clean["serious_delinquency"]).astype("Int64")
    for col in ["age", "monthly_income", "missing_income", "zero_income",
                "high_utilization", "late_code_flag", "dependents"]:
        out[col] = clean[col]
    out["revolving_utilization"] = features["revolving_utilization"].round(6)
    out["age_band_id"] = (clean["age"] // 10 * 10).clip(upper=100).astype(int)

    late = clean["late_90"]
    out["late_band_id"] = np.select(
        [clean["late_code_flag"] == 1, late == 0, late == 1, late <= 3], [5, 1, 2, 3], 4)

    out["income_band_id"] = 0
    recorded = clean.loc[clean["missing_income"] == 0, "monthly_income"]
    out.loc[recorded.index, "income_band_id"] = ntile(recorded, 10)

    out["scorecard_pd"] = scorecard.predict_proba(features)[:, 1]
    out["challenger_pd"] = challenger.predict_proba(features)[:, 1]
    out["score_band_id"] = np.digitize(out["scorecard_pd"], edges[1:-1]) + 1
    out[["scorecard_pd", "challenger_pd"]] = out[["scorecard_pd", "challenger_pd"]].round(6)
    return out


known_out = customer_table(known, X, "K")
known_out.insert(1, "sample", np.where(known.index.isin(X_train.index), "Train", "Test"))
new_out = customer_table(new, X_new, "N")
new_out.insert(1, "sample", "New")
customers = pd.concat([known_out, new_out], ignore_index=True)


# ---------------------------------------------------------------- 5. Lookup (dimension) tables
age_bands = pd.DataFrame({"age_band_id": range(20, 101, 10)})
age_bands["age_band"] = [f"{a}s" if a < 100 else "100+" for a in age_bands["age_band_id"]]
late_bands = pd.DataFrame({
    "late_band_id": range(1, 6),
    "late_band": ["0 times", "1 time", "2-3 times", "4+ times", "Code 96/98"]})
income_bands = pd.DataFrame({
    "income_band_id": range(0, 11),
    "income_band": ["Missing", "D1 (lowest)"] + [f"D{i}" for i in range(2, 10)] + ["D10 (highest)"]})
n_bands = len(edges) - 1
score_bands = pd.DataFrame({
    "score_band_id": range(1, n_bands + 1),
    "score_band": [f"{i:02d}" + (" safest" if i == 1 else " riskiest" if i == n_bands else "")
                   for i in range(1, n_bands + 1)]})

OUT.mkdir(exist_ok=True)
(OUT / ".gitignore").write_text("*.csv\n")
tables = {
    "customers": customers, "age_bands": age_bands, "late_bands": late_bands,
    "income_bands": income_bands, "score_bands": score_bands,
    "model_performance": performance, "model_drivers": drivers}
print(f"\nTables written to {OUT}")
for name, table in tables.items():
    table.to_csv(OUT / f"{name}.csv", index=False)
    size = (OUT / f"{name}.csv").stat().st_size / 1e6
    print(f"  {name + '.csv':<24}{len(table):>9,} rows {size:>6.1f} MB")


# ---------------------------------------------------------------- 6. Numbers to compare with Power BI
def rate(mask):
    return f"{100 * known_out.loc[mask, 'defaulted'].mean():.2f}%"


share = customers.pivot_table(index="score_band_id", columns="sample",
                              values="customer_key", aggfunc="count", fill_value=0)
share = share / share.sum()
psi = ((share["New"] - share["Train"]) * np.log(share["New"] / share["Train"])).sum()
auc = performance.set_index(["model", "sample"])["auc"]
checks = [
    ("Customers, all samples", f"{len(customers):,}", "251,502"),
    ("Customers, Train + Test", f"{len(known_out):,}", "149,999"),
    ("Defaults", f"{int(known_out['defaulted'].sum()):,}", "10,026"),
    ("Default rate", rate(known_out["age"] > 0), "6.68%"),
    ("Default rate, age 20s", rate(known_out["age_band_id"] == 20), "11.73%"),
    ("Default rate, 1 late 90+", rate(known_out["late_band_id"] == 2), "33.66%"),
    ("Default rate, code 96/98", rate(known_out["late_band_id"] == 5), "54.65%"),
    ("Default rate, no income", rate(known_out["income_band_id"] == 0), "5.61%"),
    ("Scorecard test Gini", f"{2 * auc['Logistic regression', 'Test'] - 1:.3f}", "0.707"),
    ("LightGBM v2 test Gini", f"{2 * auc['LightGBM v2', 'Test'] - 1:.3f}", "0.731"),
    ("PSI of the score", f"{psi:.4f}", "0.0001"),
]
print(f"\n{'Check':<28}{'This run':>12}{'Your report':>14}")
for label, value, expected in checks:
    print(f"{label:<28}{value:>12}{expected:>14}{'' if value == expected else '   <- differs'}")
