"""Train an audio-feature baseline for DEAM valence and arousal."""
from pathlib import Path
import json
import pandas as pd
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parent
data = pd.read_csv(ROOT / "processed" / "deam_derived.csv")
features = [c for c in data.columns if c not in {
    "song_id", "valence_mean", "arousal_mean", "valence_std", "arousal_std", "split"
}]
assert len(features) == 122
train = data[data.split == "train"]
valid = data[data.split == "validation"]
test = data[data.split == "test"]
records = []
models = {}
for target in ("valence_mean", "arousal_mean"):
    model = make_pipeline(
        SimpleImputer(strategy="median"),
        ExtraTreesRegressor(n_estimators=300, min_samples_leaf=2,
                            max_features=0.85, random_state=20261228,
                            n_jobs=-1),
    )
    model.fit(train[features], train[target])
    models[target] = model
    for split_name, frame in (("validation", valid), ("test", test)):
        pred = model.predict(frame[features])
        baseline = [train[target].mean()] * len(frame)
        for method, values in (("train_mean", baseline), ("extra_trees_300", pred)):
            records.append({
                "target": target,
                "split": split_name,
                "model": method,
                "n": len(frame),
                "mae": mean_absolute_error(frame[target], values),
                "rmse": mean_squared_error(frame[target], values) ** 0.5,
                "r2": r2_score(frame[target], values),
            })
metrics = pd.DataFrame(records)
out = ROOT / "results"
out.mkdir(exist_ok=True)
metrics.to_csv(out / "deam_baseline_metrics.csv", index=False, encoding="utf-8-sig")
summary = {
    "dataset": "DEAM-derived 122-feature table",
    "source_split_counts": data.split.value_counts().to_dict(),
    "features": len(features),
    "missing_train_feature_values": int(train[features].isna().sum().sum()),
    "imputation": "per-feature median fit on train only",
    "model": "ExtraTreesRegressor(n_estimators=300,min_samples_leaf=2,max_features=0.85,random_state=20261228)",
    "targets": ["valence_mean", "arousal_mean"],
    "metrics_csv": str(out / "deam_baseline_metrics.csv"),
}
(out / "deam_baseline_run.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(metrics.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
print(json.dumps(summary, ensure_ascii=False, indent=2))
