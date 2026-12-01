import networkx as nx
import numpy as np
import statsmodels.api as sm

DEFAULT_EDGES = [
    ("prior_psychiatric", "behavior"),
    ("prior_psychiatric", "medication"),
    ("medication", "metabolism"),
    ("medication", "psychiatric"),
    ("sleep", "metabolism"),
    ("sleep", "psychiatric"),
    ("nutrition", "metabolism"),
    ("nutrition", "psychiatric"),
    ("metabolism", "psychiatric"),
    ("psychiatric", "next_behavior"),
    ("next_behavior", "next_metabolism"),
    ("selection", "nutrition"),
    ("selection", "psychiatric"),
]


def identify(edges, treatment, outcome, adjustment, assumptions):
    graph = nx.DiGraph(edges)
    if not nx.is_directed_acyclic_graph(graph):
        raise ValueError("Feedback must be time-indexed into an acyclic graph")
    required = {
        "no_unmeasured_confounding",
        "temporal_order",
        "positivity",
        "consistency",
        "selection_justified",
    }
    if not required <= assumptions or treatment not in graph or outcome not in graph:
        return {
            "status": "hypothesis_only",
            "reason": "Identification assumptions or variables missing",
            "effect": None,
        }
    if any(v not in graph for v in adjustment):
        raise ValueError("Adjustment variable absent from graph")
    if set(adjustment) & nx.descendants(graph, treatment):
        return {
            "status": "hypothesis_only",
            "reason": "Post-treatment adjustment/mediation requires a different estimand",
            "effect": None,
        }
    backdoor = graph.copy()
    backdoor.remove_edges_from(list(backdoor.out_edges(treatment)))
    if not nx.is_d_separator(backdoor, {treatment}, {outcome}, set(adjustment)):
        return {"status": "hypothesis_only", "reason": "Unblocked backdoor path", "effect": None}
    return {
        "status": "identified_under_assumptions",
        "estimand": "average total effect",
        "adjustment": adjustment,
        "limitations": "Graph correctness and unmeasured confounding cannot be verified from these data",
    }


def estimate_effect(frame, treatment, outcome, adjustment, edges, assumptions):
    identification = identify(edges, treatment, outcome, adjustment, set(assumptions))
    if identification["status"] != "identified_under_assumptions":
        return identification
    data = frame[[treatment, outcome, *adjustment]].dropna()
    if len(data) < 30 or set(data[treatment].unique()) != {0, 1}:
        return {
            "status": "hypothesis_only",
            "reason": "Insufficient binary treatment support",
            "effect": None,
        }
    if min(data[treatment].value_counts()) < 10:
        return {"status": "hypothesis_only", "reason": "Insufficient overlap", "effect": None}
    design = sm.add_constant(data[[treatment, *adjustment]])
    fit = sm.OLS(data[outcome], design).fit(cov_type="HC3")
    # Bayesian Normal approximation to a conditional linear model; no causal claim beyond assumptions.
    se = float(fit.bse[treatment])
    effect = float(fit.params[treatment])
    rng = np.random.default_rng(42)
    draws = rng.normal(effect, se, 2000)
    return {
        **identification,
        "status": "experimental_effect_under_assumptions",
        "effect": effect,
        "interval95": np.quantile(draws, [0.025, 0.975]).tolist(),
        "n": len(data),
        "sensitivity_bias_offsets": {str(b): effect - b for b in [-1, 0, 1]},
        "method": "linear g-computation reference with HC3 Normal approximate posterior",
        "clinical_use": False,
    }


def transport_check(source, target, columns):
    shifts = {}
    for code in columns:
        a = source[code].dropna()
        b = target[code].dropna()
        scale = np.sqrt((a.var() + b.var()) / 2)
        shifts[code] = float(abs(a.mean() - b.mean()) / scale) if scale > 0 else None
    return {
        "status": "requires_review",
        "standardized_mean_differences": shifts,
        "transfer_validated": False,
        "limitation": "Marginal similarity does not establish conditional effect or model transportability",
    }


def bayesian_effect(
    frame, treatment, outcome, adjustment, group_column, edges, assumptions, draws=500, tune=500
):
    """Posterior effect conditional on an identified DAG and a linear no-interaction estimand."""
    from ml.research.bayesian import distribution, fit_hierarchical

    identification = identify(edges, treatment, outcome, adjustment, set(assumptions))
    if identification["status"] != "identified_under_assumptions":
        return identification
    data = frame[[treatment, outcome, group_column, *adjustment]].dropna()
    if len(data) < 30 or set(data[treatment].unique()) != {0, 1}:
        return {
            "status": "hypothesis_only",
            "effect": None,
            "reason": "Insufficient treatment support",
        }
    fit = fit_hierarchical(
        data[[treatment, *adjustment]], data[outcome], data[group_column].tolist(), draws, tune
    )
    beta = fit.posterior.posterior.beta.values[:, :, 0].reshape(-1) * fit.y_scale / fit.x_scale[0]
    return {
        **identification,
        "status": "experimental_causal_posterior_under_assumptions",
        "clinical_use": False,
        "posterior": distribution(beta),
        "diagnostics": fit.diagnostics,
        "limitations": "Conditional linear model; nonidentifiability, selection, mediation and transport assumptions remain external to MCMC convergence",
    }
