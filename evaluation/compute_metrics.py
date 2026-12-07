"""
Computes Accuracy, Macro Precision/Recall/F1, Cohen's Kappa, and the
headline "Recall on Not Reported items" metric, per version (V1-V4),
from run_ablation.py's output CSV plus a human-labelled ground truth CSV.

This is the ONLY place report numbers should come from -- never hand-type
a metric into the report or slides; always re-run this script and copy
its printed table.

Usage:
    python compute_metrics.py --predictions ablation_results.csv --ground-truth sample_ground_truth.csv
"""

import argparse
import sys

import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    cohen_kappa_score,
    precision_recall_fscore_support,
)

VERDICT_LABELS = ["Reported", "Partly Reported", "Not Reported", "Check Manually", "Not Applicable"]


def load_and_merge(predictions_csv: str, ground_truth_csv: str) -> pd.DataFrame:
    preds = pd.read_csv(predictions_csv)
    truth = pd.read_csv(ground_truth_csv)

    truth["item_id"] = truth["item_id"].astype(str)
    preds["item_id"] = preds["item_id"].astype(str)

    merged = preds.merge(truth, on=["paper", "item_id"], how="inner", suffixes=("", "_truth"))
    if merged.empty:
        raise ValueError(
            "No matching (paper, item_id) rows between predictions and ground "
            "truth -- check that 'paper' filenames match exactly in both CSVs."
        )
    return merged


def compute_metrics_for_version(df: pd.DataFrame, version: str) -> dict:
    sub = df[df["version"] == version]
    y_true = sub["true_verdict"]
    y_pred = sub["predicted_verdict"]

    accuracy = accuracy_score(y_true, y_pred)
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=VERDICT_LABELS, average="macro", zero_division=0
    )
    kappa = cohen_kappa_score(y_true, y_pred, labels=VERDICT_LABELS)

    # Headline metric: of the items that are TRULY "Not Reported", how many
    # did this version correctly catch? This directly measures the
    # over-generosity problem GuideLens is built to fix.
    not_reported_mask = y_true == "Not Reported"
    if not_reported_mask.sum() > 0:
        caught = ((y_true == "Not Reported") & (y_pred == "Not Reported")).sum()
        not_reported_recall = caught / not_reported_mask.sum()
    else:
        not_reported_recall = float("nan")

    result = {
        "version": version,
        "n_items": len(sub),
        "accuracy": round(accuracy, 3),
        "macro_precision": round(precision, 3),
        "macro_recall": round(recall, 3),
        "macro_f1": round(f1, 3),
        "cohen_kappa": round(kappa, 3),
        "not_reported_recall": round(not_reported_recall, 3) if not_reported_mask.sum() > 0 else None,
    }

    if version == "V4":
        check_manually_pct = (y_pred == "Check Manually").mean()
        remaining = sub[y_pred != "Check Manually"]
        if len(remaining) > 0:
            auto_accuracy = accuracy_score(remaining["true_verdict"], remaining["predicted_verdict"])
        else:
            auto_accuracy = float("nan")
        result["check_manually_pct"] = round(check_manually_pct, 3)
        result["accuracy_excl_check_manually"] = round(auto_accuracy, 3)

    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--predictions", required=True)
    ap.add_argument("--ground-truth", required=True)
    ap.add_argument("--out", default=None, help="Optional path to also save the metrics table as CSV.")
    args = ap.parse_args()

    merged = load_and_merge(args.predictions, args.ground_truth)
    versions = sorted(merged["version"].unique())

    rows = [compute_metrics_for_version(merged, v) for v in versions]
    table = pd.DataFrame(rows)
    print(table.to_string(index=False))

    if args.out:
        table.to_csv(args.out, index=False)
        print(f"\nSaved to {args.out}")


if __name__ == "__main__":
    main()
