import hashlib
import random
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import joblib
import numpy as np
import pandas as pd
from django.core.files.base import ContentFile
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from data_imports.models import HistoricalOutcome
from features.models import FeatureRecord
from features.services import FEATURE_FIELDS, FEATURE_SCHEMA_VERSION

from .models import ModelVersion


class TrainingDataError(Exception):
    pass


@dataclass(frozen=True)
class DatasetSplit:
    train: pd.DataFrame
    validation: pd.DataFrame
    test: pd.DataFrame

    @property
    def latest_term(self):
        return self.test["term_code"].iloc[0]

    @property
    def fingerprint(self):
        payload = "|".join(
            f"{name}:{','.join(frame['record_key'].astype(str))}"
            for name, frame in (
                ("train", self.train),
                ("validation", self.validation),
                ("test", self.test),
            )
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class TrainingResult:
    candidates: list
    selected: ModelVersion
    split: DatasetSplit
    data_fingerprint: str


def load_training_dataset():
    latest_outcomes = {}
    for outcome in HistoricalOutcome.objects.order_by(
        "enrollment_id",
        "-published_at",
    ).values("enrollment_id", "final_total_score"):
        latest_outcomes.setdefault(
            outcome["enrollment_id"],
            float(outcome["final_total_score"]),
        )

    feature_records = (
        FeatureRecord.objects.filter(snapshot__status="READY")
        .select_related(
            "snapshot__course_offering__term",
            "enrollment__student",
        )
        .order_by("enrollment_id", "-snapshot__created_at")
    )
    rows = []
    seen_enrollment_ids = set()
    for record in feature_records:
        if record.enrollment_id in seen_enrollment_ids:
            continue
        seen_enrollment_ids.add(record.enrollment_id)
        final_score = latest_outcomes.get(record.enrollment_id)
        if final_score is None:
            continue
        offering = record.snapshot.course_offering
        row = {
            "record_key": f"{record.enrollment.student.student_no}:{offering.pk}",
            "student_no": record.enrollment.student.student_no,
            "offering_id": offering.pk,
            "term_code": offering.term.code,
            "term_start_date": offering.term.start_date,
            "final_total_score": final_score,
            "label": int(final_score < 60),
            **{field: record.features.get(field) for field in FEATURE_FIELDS},
        }
        rows.append(row)

    if not rows:
        raise TrainingDataError("没有可训练的特征快照和历史结果")
    frame = pd.DataFrame(rows)
    if frame["label"].nunique() < 2:
        raise TrainingDataError("训练数据必须同时包含及格和不及格样本")
    return frame.sort_values("record_key", ignore_index=True)


def split_training_dataset(dataset, *, seed=42):
    latest_start = dataset["term_start_date"].max()
    latest_rows = dataset[dataset["term_start_date"] == latest_start]
    latest_students = sorted(latest_rows["student_no"].unique())
    if len(latest_students) < 4:
        raise TrainingDataError("最后学期学生数量不足，无法建立独立测试集")

    rng = random.Random(seed)
    test_count = max(1, int(round(len(latest_students) * 0.20)))
    test_students = set(rng.sample(latest_students, test_count))
    test = latest_rows[latest_rows["student_no"].isin(test_students)].copy()

    remaining = dataset[~dataset["student_no"].isin(test_students)]
    remaining_students = sorted(remaining["student_no"].unique())
    if len(remaining_students) < 3:
        raise TrainingDataError("去除测试学生后训练数据不足")
    validation_count = max(1, int(round(len(remaining_students) * 0.20)))
    validation_students = set(
        rng.sample(remaining_students, validation_count)
    )
    validation = remaining[remaining["student_no"].isin(validation_students)].copy()
    train = remaining[~remaining["student_no"].isin(validation_students)].copy()
    if train.empty or validation.empty or test.empty:
        raise TrainingDataError("训练、验证或测试集为空")
    return DatasetSplit(train=train, validation=validation, test=test)


def train_and_compare_models(*, actor, seed=42, n_estimators=100):
    dataset = load_training_dataset()
    split = split_training_dataset(dataset, seed=seed)
    data_fingerprint = _frame_fingerprint(dataset)
    algorithms = (
        ModelVersion.Algorithm.LOGISTIC_REGRESSION,
        ModelVersion.Algorithm.RANDOM_FOREST,
        ModelVersion.Algorithm.XGBOOST,
    )
    candidates = []
    validation_metrics = {}
    pipelines = {}
    for algorithm in algorithms:
        pipeline, params = _build_pipeline(
            algorithm,
            train=split.train,
            seed=seed,
            n_estimators=n_estimators,
        )
        pipeline.fit(split.train[list(FEATURE_FIELDS)], split.train["label"])
        metrics = _classification_metrics(
            split.validation["label"],
            pipeline.predict(split.validation[list(FEATURE_FIELDS)]),
            pipeline.predict_proba(split.validation[list(FEATURE_FIELDS)])[:, 1],
        )
        metrics["selection_score"] = (
            metrics["recall"]
            + 0.1 * (metrics["auc"] or 0)
            - 0.25 * metrics["false_positive_rate"]
        )
        version = ModelVersion(
            algorithm=algorithm,
            state=ModelVersion.State.EVALUATED,
            dataset_version="feature-records-v1",
            data_fingerprint=data_fingerprint,
            split_fingerprint=split.fingerprint,
            feature_schema_version=FEATURE_SCHEMA_VERSION,
            hyperparameters=params,
            metrics={"validation": metrics, "test": None},
            class_balance=_class_balance(split.train),
            training_rows=len(split.train),
            validation_rows=len(split.validation),
            test_rows=len(split.test),
            created_by=actor,
        )
        _save_artifact(version, pipeline)
        version.save()
        candidates.append(version)
        validation_metrics[algorithm] = metrics
        pipelines[algorithm] = pipeline

    selected_algorithm = max(
        validation_metrics,
        key=lambda key: validation_metrics[key]["selection_score"],
    )
    selected = next(
        version
        for version in candidates
        if version.algorithm == selected_algorithm
    )
    selected.is_selected = True
    selected.save(update_fields=["is_selected"])

    combined = pd.concat([split.train, split.validation], ignore_index=True)
    selected_pipeline, _ = _build_pipeline(
        selected_algorithm,
        train=combined,
        seed=seed,
        n_estimators=n_estimators,
    )
    selected_pipeline.fit(combined[list(FEATURE_FIELDS)], combined["label"])
    test_metrics = _classification_metrics(
        split.test["label"],
        selected_pipeline.predict(split.test[list(FEATURE_FIELDS)]),
        selected_pipeline.predict_proba(split.test[list(FEATURE_FIELDS)])[:, 1],
    )
    selected.metrics["test"] = test_metrics
    _save_artifact(selected, selected_pipeline)
    selected.save(update_fields=["artifact", "metrics"])
    return TrainingResult(
        candidates=candidates,
        selected=selected,
        split=split,
        data_fingerprint=data_fingerprint,
    )


def predict_with_factors(model_version, features, top_n=3):
    artifact = joblib.load(model_version.artifact.path)
    pipeline = artifact["pipeline"]
    feature_names = artifact["feature_names"]
    frame = pd.DataFrame(features)
    transformed = pipeline.named_steps["preprocess"].transform(frame)
    model = pipeline.named_steps["model"]
    probabilities = model.predict_proba(transformed)[:, 1]

    if model_version.algorithm == ModelVersion.Algorithm.LOGISTIC_REGRESSION:
        contributions = np.asarray(transformed) * model.coef_[0]
    else:
        import shap

        values = shap.TreeExplainer(model).shap_values(transformed)
        if isinstance(values, list):
            contributions = np.asarray(values[1])
        elif getattr(values, "ndim", 0) == 3:
            contributions = np.asarray(values)[:, :, 1]
        else:
            contributions = np.asarray(values)
    if contributions.ndim == 1:
        contributions = contributions.reshape(1, -1)

    factor_rows = []
    for row_contributions in contributions:
        ranked = sorted(
            zip(feature_names, row_contributions),
            key=lambda item: abs(float(item[1])),
            reverse=True,
        )[:top_n]
        factor_rows.append(
            [
                {
                    "feature": feature,
                    "contribution": float(contribution),
                    "direction": (
                        "increase" if contribution >= 0 else "decrease"
                    ),
                }
                for feature, contribution in ranked
            ]
        )
    return [float(value) for value in probabilities], factor_rows


def explain_model_prediction(model_version, features, top_n=3):
    row = {field: features.get(field) for field in FEATURE_FIELDS}
    _, factors = predict_with_factors(model_version, [row], top_n=top_n)
    return factors[0]


def _build_pipeline(algorithm, *, train, seed, n_estimators):
    if algorithm == ModelVersion.Algorithm.LOGISTIC_REGRESSION:
        numeric = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
            ]
        )
        model = LogisticRegression(
            max_iter=1000,
            class_weight="balanced",
            random_state=seed,
        )
        params = {
            "max_iter": 1000,
            "class_weight": "balanced",
            "random_state": seed,
        }
    elif algorithm == ModelVersion.Algorithm.RANDOM_FOREST:
        numeric = Pipeline([("imputer", SimpleImputer(strategy="median"))])
        model = RandomForestClassifier(
            n_estimators=n_estimators,
            min_samples_leaf=2,
            class_weight="balanced",
            random_state=seed,
            n_jobs=1,
        )
        params = {
            "n_estimators": n_estimators,
            "min_samples_leaf": 2,
            "class_weight": "balanced",
            "random_state": seed,
        }
    else:
        positive = max(1, int(train["label"].sum()))
        negative = max(1, len(train) - positive)
        numeric = Pipeline([("imputer", SimpleImputer(strategy="median"))])
        model = XGBClassifier(
            n_estimators=n_estimators,
            max_depth=3,
            learning_rate=0.08,
            subsample=0.9,
            colsample_bytree=0.9,
            scale_pos_weight=negative / positive,
            eval_metric="logloss",
            random_state=seed,
            n_jobs=1,
        )
        params = {
            "n_estimators": n_estimators,
            "max_depth": 3,
            "learning_rate": 0.08,
            "subsample": 0.9,
            "colsample_bytree": 0.9,
            "scale_pos_weight": float(negative / positive),
            "eval_metric": "logloss",
            "random_state": seed,
        }
    preprocess = ColumnTransformer(
        [("numeric", numeric, list(FEATURE_FIELDS))]
    )
    pipeline = Pipeline(
        [
            ("preprocess", preprocess),
            ("model", model),
        ]
    )
    return pipeline, params


def _classification_metrics(y_true, y_pred, probabilities):
    labels = np.asarray(y_true, dtype=int)
    predictions = np.asarray(y_pred, dtype=int)
    probabilities = np.asarray(probabilities, dtype=float)
    matrix = confusion_matrix(labels, predictions, labels=[0, 1])
    tn, fp, fn, tp = matrix.ravel()
    auc = (
        float(roc_auc_score(labels, probabilities))
        if len(set(labels)) == 2
        else None
    )
    return {
        "accuracy": float(accuracy_score(labels, predictions)),
        "recall": float(recall_score(labels, predictions, zero_division=0)),
        "precision": float(precision_score(labels, predictions, zero_division=0)),
        "f1": float(f1_score(labels, predictions, zero_division=0)),
        "false_positive_rate": (
            float(fp / (fp + tn)) if fp + tn else 0.0
        ),
        "auc": auc,
        "brier_score": float(np.mean((probabilities - labels) ** 2)),
        "confusion_matrix": {
            "tn": int(tn),
            "fp": int(fp),
            "fn": int(fn),
            "tp": int(tp),
        },
    }


def _save_artifact(model_version, pipeline):
    with TemporaryDirectory() as directory:
        path = Path(directory) / "model.joblib"
        joblib.dump(
            {
                "pipeline": pipeline,
                "feature_names": list(FEATURE_FIELDS),
                "algorithm": model_version.algorithm,
            },
            path,
        )
        model_version.artifact.save(
            f"{model_version.algorithm.lower()}-{uuid4().hex}.joblib",
            ContentFile(path.read_bytes()),
            save=False,
        )


def _class_balance(frame):
    counts = frame["label"].value_counts().to_dict()
    return {
        "pass": int(counts.get(0, 0)),
        "fail": int(counts.get(1, 0)),
    }


def _frame_fingerprint(frame):
    columns = ["record_key", "label", *FEATURE_FIELDS]
    payload = frame[columns].sort_values("record_key").to_csv(index=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
