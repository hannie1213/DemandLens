import numpy as np
from sklearn.base import BaseEstimator, RegressorMixin, clone
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.ensemble import AdaBoostRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from sklearn.svm import SVR
from sklearn.tree import DecisionTreeRegressor

MODEL_NAMES = ("knn", "tree", "rf", "linear", "svr", "ada", "xgb", "lgbm", "cat")
TARGET_TYPES = ("raw", "relative", "delta", "logratio")
SCALED_MODELS = ("knn", "linear", "svr")
COUNT_SUFFIXES = ("_total", "_avg")
SCALE_COLUMN = "purchase_last7_total"

DEFAULT_PARAMS = {
    "knn": {"n_neighbors": 5, "weights": "distance"},
    "tree": {"max_depth": 5, "min_samples_leaf": 5},
    "rf": {"n_estimators": 200, "max_depth": None, "min_samples_leaf": 2, "max_features": 1.0},
    "linear": {},
    "svr": {"C": 1.0, "epsilon": 0.1, "gamma": "scale"},
    "ada": {"n_estimators": 100, "learning_rate": 0.05, "max_depth": 3},
    "xgb": {"n_estimators": 300, "learning_rate": 0.05, "max_depth": 4, "subsample": 0.8, "colsample_bytree": 0.8, "min_child_weight": 5},
    "lgbm": {"n_estimators": 300, "learning_rate": 0.05, "num_leaves": 15, "min_child_samples": 20, "subsample": 0.8, "subsample_freq": 1, "colsample_bytree": 0.8},
    "cat": {"iterations": 300, "learning_rate": 0.05, "depth": 4},
}

TUNING_GRIDS = {
    "knn": {"n_neighbors": [3, 5, 7, 10, 15], "weights": ["uniform", "distance"]},
    "tree": {"max_depth": [3, 5, 8, None], "min_samples_leaf": [1, 3, 5, 10]},
    "rf": {
        "n_estimators": [200],
        "max_depth": [5, 10, None],
        "min_samples_leaf": [1, 3, 5],
        "max_features": [0.5, 1.0],
    },
    "linear": {},
    "svr": {"C": [0.3, 1.0, 3.0], "epsilon": [0.05, 0.1, 0.3]},
    "ada": {"n_estimators": [50, 200], "learning_rate": [0.03, 0.3], "max_depth": [2, 4]},
    "xgb": {"n_estimators": [150, 400], "learning_rate": [0.03, 0.1], "max_depth": [2, 4], "objective": ["reg:squarederror", "reg:pseudohubererror", "reg:absoluteerror"]},
    "lgbm": {"n_estimators": [150, 400], "learning_rate": [0.03, 0.1], "num_leaves": [7, 15], "objective": ["regression", "huber", "regression_l1"]},
    "cat": {"iterations": [200, 500], "learning_rate": [0.03, 0.1], "depth": [3, 6], "loss_function": ["RMSE", "MAE"]},
}


def count_columns(feature_cols):
    return [c for c in feature_cols if c.endswith(COUNT_SUFFIXES)]


def _estimator(name, params, seed):
    params = dict(params)
    if name == "linear":
        return LinearRegression(**params)
    if name == "svr":
        return TransformedTargetRegressor(SVR(**params), transformer=StandardScaler())
    if name == "ada":
        depth = params.pop("max_depth", 3)
        return AdaBoostRegressor(DecisionTreeRegressor(max_depth=depth, random_state=seed), random_state=seed, **params)
    if name == "xgb":
        from xgboost import XGBRegressor
        return XGBRegressor(random_state=seed, n_jobs=1, verbosity=0, **params)
    if name == "lgbm":
        from lightgbm import LGBMRegressor
        return LGBMRegressor(random_state=seed, n_jobs=1, verbose=-1, **params)
    if name == "cat":
        from catboost import CatBoostRegressor
        return CatBoostRegressor(random_seed=seed, thread_count=1, verbose=0, allow_writing_files=False, **params)
    if name == "knn":
        return KNeighborsRegressor(**params)
    if name == "tree":
        return DecisionTreeRegressor(random_state=seed, **params)
    if name == "rf":
        return RandomForestRegressor(random_state=seed, n_jobs=1, **params)
    raise ValueError(f"Unknown model {name!r}; expected one of {MODEL_NAMES}")


class _Scaled(RegressorMixin, BaseEstimator):
    def __init__(self, regressor=None, scale_column=SCALE_COLUMN):
        self.regressor = regressor
        self.scale_column = scale_column

    def _scale(self, X):
        return np.asarray(X[self.scale_column], dtype=float)


class DeltaTargetRegressor(_Scaled):
    def fit(self, X, y):
        self.regressor_ = clone(self.regressor)
        self.regressor_.fit(X, np.asarray(y, dtype=float) - self._scale(X))
        return self

    def predict(self, X):
        return self._scale(X) + self.regressor_.predict(X)


class LogRatioTargetRegressor(_Scaled):
    def fit(self, X, y):
        self.regressor_ = clone(self.regressor)
        self.regressor_.fit(X, np.log1p(np.asarray(y, dtype=float)) - np.log1p(self._scale(X)))
        return self

    def predict(self, X):
        return np.expm1(np.log1p(self._scale(X)) + self.regressor_.predict(X))


class ShrinkToLastWeekRegressor(_Scaled):
    def __init__(self, regressor=None, weight=1.0, scale_column=SCALE_COLUMN):
        self.regressor = regressor
        self.weight = weight
        self.scale_column = scale_column

    def fit(self, X, y):
        self.regressor_ = clone(self.regressor)
        self.regressor_.fit(X, y)
        return self

    def predict(self, X):
        base = self._scale(X)
        inner = np.clip(self.regressor_.predict(X), 0, None)
        return base + self.weight * (inner - base)


class RelativeTargetRegressor(RegressorMixin, BaseEstimator):
    def __init__(self, regressor=None, scale_column=SCALE_COLUMN):
        self.regressor = regressor
        self.scale_column = scale_column

    def _scale(self, X):
        return np.asarray(X[self.scale_column], dtype=float) + 1.0

    def fit(self, X, y):
        self.regressor_ = clone(self.regressor)
        self.regressor_.fit(X, np.asarray(y, dtype=float) / self._scale(X))
        return self

    def predict(self, X):
        return self.regressor_.predict(X) * self._scale(X)


def get_model(name, params=None, feature_cols=None, target="raw", seed=42, shrink=None):
    model = _get_model(name, params, feature_cols, target, seed)
    if shrink is None:
        return model
    return ShrinkToLastWeekRegressor(model, shrink)


def _get_model(name, params=None, feature_cols=None, target="raw", seed=42):
    if target not in TARGET_TYPES:
        raise ValueError(f"Unknown target {target!r}; expected one of {TARGET_TYPES}")
    merged = dict(DEFAULT_PARAMS.get(name, {}))
    merged.update(params or {})
    logs = count_columns(feature_cols or [])
    steps = [(
        "log_counts",
        ColumnTransformer(
            [("log1p", FunctionTransformer(np.log1p), logs)],
            remainder="passthrough",
            verbose_feature_names_out=False,
        ),
    )]
    if name in SCALED_MODELS:
        steps.append(("scale", StandardScaler()))
    steps.append(("model", _estimator(name, merged, seed)))
    pipeline = Pipeline(steps)
    if target == "relative":
        return RelativeTargetRegressor(pipeline)
    if target == "delta":
        return DeltaTargetRegressor(pipeline)
    if target == "logratio":
        return LogRatioTargetRegressor(pipeline)
    return pipeline
