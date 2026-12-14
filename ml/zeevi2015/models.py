"""Zeevi 2015 predictor and equivalent configurations in modern libraries.

[PAPER] "stochastic gradient boosting regression, such that 80% of the samples and 40% of the
features were randomly sampled for each estimator. The depth of the tree at each estimator was
not limited, but leaves were restricted to have at least 60 instances (meals). We used 4000
estimators with a learning rate of 0.002."
[SUPP] "Our predictor is based on code adapted from the sklearn 0.15.2 GradientBoostingRegressor
class".

Important nuance: stock sklearn ``max_features`` samples features **per split**, whereas the paper
says per **estimator**. That is presumably what "adapted" refers to, but the adapted code was not
published. ``ZeeviSGB`` implements the paper's wording literally (least-squares Friedman 2001/2002
boosting; mean initialisation; per-tree 80% row subsample without replacement; per-tree 40%
feature subsample; unlimited depth; min 60 meals per leaf). The other factories are the closest
equivalents in each library; differences are listed in ``LIBRARY_NOTES``.
"""

from __future__ import annotations

from typing import Callable

import numpy as np
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import ElasticNet, LinearRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeRegressor

ZEEVI = {
    "n_estimators": 4000,
    "learning_rate": 0.002,
    "row_fraction": 0.8,
    "feature_fraction": 0.4,
    "max_depth": None,
    "min_leaf": 60,
}


class ZeeviSGB(RegressorMixin, BaseEstimator):
    def __init__(
        self,
        n_estimators=4000,
        learning_rate=0.002,
        row_fraction=0.8,
        feature_fraction=0.4,
        min_leaf=60,
        max_depth=None,
        random_state=0,
    ):
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.row_fraction = row_fraction
        self.feature_fraction = feature_fraction
        self.min_leaf = min_leaf
        self.max_depth = max_depth
        self.random_state = random_state

    def fit(self, X, y):
        X = np.asarray(X, float)
        y = np.asarray(y, float)
        rng = np.random.default_rng(self.random_state)
        n, p = X.shape
        n_rows = max(int(round(self.row_fraction * n)), 1)
        n_cols = max(int(round(self.feature_fraction * p)), 1)
        self.init_ = float(y.mean())
        pred = np.full(n, self.init_)
        self.trees_, self.cols_ = [], []
        self.feature_use_ = np.zeros(p, int)
        for _ in range(self.n_estimators):
            rows = rng.choice(n, n_rows, replace=False)
            cols = np.sort(rng.choice(p, n_cols, replace=False))
            tree = DecisionTreeRegressor(
                min_samples_leaf=self.min_leaf,
                max_depth=self.max_depth,
                random_state=int(rng.integers(2**31 - 1)),
            )
            tree.fit(X[np.ix_(rows, cols)], y[rows] - pred[rows])
            pred += self.learning_rate * tree.predict(X[:, cols])
            self.trees_.append(tree)
            self.cols_.append(cols)
            used = tree.tree_.feature[tree.tree_.feature >= 0]
            self.feature_use_[cols[np.unique(used)]] += 1
        self.n_features_in_ = p
        return self

    def predict(self, X):
        X = np.asarray(X, float)
        out = np.full(len(X), self.init_)
        for tree, cols in zip(self.trees_, self.cols_):
            out += self.learning_rate * tree.predict(X[:, cols])
        return out


def _imputed(model):
    return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), model)


def zeevi_sgb(seed=0, **kw):
    return ZeeviSGB(random_state=seed, **{**_zkw(), **kw})


def _zkw():
    return {
        "n_estimators": ZEEVI["n_estimators"],
        "learning_rate": ZEEVI["learning_rate"],
        "row_fraction": ZEEVI["row_fraction"],
        "feature_fraction": ZEEVI["feature_fraction"],
        "min_leaf": ZEEVI["min_leaf"],
    }


def sklearn_gbr_stock(seed=0):
    """Stock sklearn GBR with Zeevi values; max_features is per split here."""
    return _imputed(
        GradientBoostingRegressor(
            loss="squared_error",
            n_estimators=4000,
            learning_rate=0.002,
            subsample=0.8,
            max_features=0.4,
            max_depth=None,
            min_samples_leaf=60,
            random_state=seed,
        )
    )


def xgboost_zeevi(seed=0):
    from xgboost import XGBRegressor

    return XGBRegressor(
        n_estimators=4000,
        learning_rate=0.002,
        subsample=0.8,
        colsample_bytree=0.4,
        tree_method="hist",
        grow_policy="lossguide",
        max_depth=0,
        max_leaves=0,
        min_child_weight=60,  # squared error: hessian = 1 per row -> >= 60 meals per leaf
        reg_lambda=0.0,
        reg_alpha=0.0,
        gamma=0.0,
        random_state=seed,
        n_jobs=4,
    )


def lightgbm_zeevi(seed=0):
    from lightgbm import LGBMRegressor

    return LGBMRegressor(
        n_estimators=4000,
        learning_rate=0.002,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.4,
        max_depth=-1,
        num_leaves=4096,
        min_child_samples=60,
        min_child_weight=0.0,
        reg_lambda=0.0,
        min_split_gain=0.0,
        random_state=seed,
        n_jobs=4,
        verbose=-1,
    )


def catboost_zeevi(seed=0):
    from catboost import CatBoostRegressor

    return CatBoostRegressor(
        iterations=4000,
        learning_rate=0.002,
        grow_policy="Lossguide",
        max_leaves=64,
        depth=16,
        min_data_in_leaf=60,
        rsm=0.4,
        bootstrap_type="Bernoulli",
        subsample=0.8,
        l2_leaf_reg=1e-6,
        random_seed=seed,
        verbose=False,
        thread_count=4,
        allow_writing_files=False,
    )


LIBRARY_NOTES = {
    "zeevi_sgb": "Literal reading of the paper: per-tree rows 80% and features 40%.",
    "sklearn_gbr_stock": "Feature sampling per split (not per tree); median-imputed inputs.",
    "xgboost_zeevi": "Histogram splits (256 bins); per-tree column sampling; lossguide, no depth "
    "limit; min_child_weight=60 equals 60 meals for squared error; no L2.",
    "lightgbm_zeevi": "Histogram splits; feature_fraction per tree; min_data_in_leaf=60; "
    "num_leaves cap 4096 (never binding at these sizes); no L2.",
    "catboost_zeevi": "Lossguide with max_leaves 64 and depth 16 caps (CatBoost cannot be "
    "unbounded); rsm samples features per split; quantised borders; tiny L2.",
}

ZEEVI_FAMILY: dict[str, Callable] = {
    "zeevi_sgb": zeevi_sgb,
    "sklearn_gbr_stock": sklearn_gbr_stock,
    "xgboost_zeevi": xgboost_zeevi,
    "lightgbm_zeevi": lightgbm_zeevi,
    "catboost_zeevi": catboost_zeevi,
}


def linear(seed=0):
    return make_pipeline(
        SimpleImputer(strategy="median", keep_empty_features=True),
        StandardScaler(),
        LinearRegression(),
    )


def ridge(seed=0):
    return make_pipeline(
        SimpleImputer(strategy="median", keep_empty_features=True),
        StandardScaler(),
        Ridge(alpha=10.0),
    )


def elastic_net(seed=0):
    return make_pipeline(
        SimpleImputer(strategy="median", keep_empty_features=True),
        StandardScaler(),
        ElasticNet(alpha=1.0, l1_ratio=0.5, max_iter=20000),
    )
