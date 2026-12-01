from pathlib import Path

import nbformat as nbf

bootstrap = """from pathlib import Path
import os, sys
ROOT = next(p for p in (Path.cwd(), *Path.cwd().parents) if (p / "pyproject.toml").exists())
os.chdir(ROOT)
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
"""
books = {
    "01_data_and_rights": [
        (
            "markdown",
            "Public human research data only. Review research/registry/datasets.json. Acquisition scripts refuse changed rights/versions and do not support controlled resources. Raw individual data stay out of version control.",
        ),
        ("code", bootstrap),
        (
            "code",
            'import json\nregistry=json.load(open("research/registry/datasets.json"))\n[(r["key"],r["access"],r["commercial_use"]) for r in registry]',
        ),
        (
            "code",
            'import runpy\nrunpy.run_path("scripts/research_download_nhanes.py",run_name="__main__")\nrunpy.run_path("scripts/research_download_cgm.py",run_name="__main__")',
        ),
    ],
    "02_real_world_baselines": [
        (
            "markdown",
            "Rerun the predefined pipelines; report poor or null added value. NHANES is cross-sectional; temporal cohort generalization is distinct from within-person forecasting. Duke-to-BUT is independent-cohort observational validation, not treatment validation.",
        ),
        ("code", bootstrap),
        (
            "code",
            'import runpy\nfor script in ["research_baselines.py","research_cgm.py","research_external_validation.py"]:\n    runpy.run_path("scripts/"+script,run_name="__main__")',
        ),
        ("code", 'import json\njson.load(open("research/reports/nhanes-baselines.json"))'),
    ],
    "03_bayesian_and_synthetic": [
        (
            "markdown",
            "PyMC models use weak regularizing priors. Sampling convergence does not establish accuracy. No diagnostic or causal model is released. Empirical copula synthesis is not differentially private or independent clinical validation.",
        ),
        ("code", bootstrap),
        (
            "code",
            'import runpy\nrunpy.run_path("scripts/research_bayesian.py",run_name="__main__")\nrunpy.run_path("scripts/research_meal_bayesian.py",run_name="__main__")',
        ),
        ("code", 'import json\njson.load(open("research/reports/synthetic-validation.json"))'),
    ],
    "04_identification_and_information": [
        (
            "markdown",
            "These are explicit mathematical examples, not human treatment-effect estimates or diagnostic recommendations. Actual patient experiments require assigned clinicians and separate research consent in the API.",
        ),
        ("code", bootstrap),
        (
            "code",
            'from ml.research.causal import identify\nedges=[("medication","metabolism"),("medication","symptoms"),("metabolism","symptoms")]\nidentify(edges,"metabolism","symptoms",[],set())',
        ),
        (
            "code",
            "from ml.research.bayesian import normal_update, propagate_connected\nnormal_update(7.,1.,8.,1.)",
        ),
        (
            "code",
            'from ml.research.individual import value_of_information\nvalue_of_information(1.,[{"name":"repeat observation","sensitivity":1.,"noise_variance":1.,"reliability":.8,"relevance":1.,"cost":20.,"burden":1.,"cost_weight":.01,"burden_weight":.1}])',
        ),
    ],
}
for name, cells in books.items():
    book = nbf.v4.new_notebook(
        cells=[
            nbf.v4.new_code_cell(content) if kind == "code" else nbf.v4.new_markdown_cell(content)
            for kind, content in cells
        ]
    )
    book.metadata = {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
        "execution_note": "Notebook not executed in this session; underlying acquisition/training scripts were executed separately. No fabricated cell outputs.",
    }
    nbf.validate(book)
    nbf.write(book, Path("research/notebooks") / (name + ".ipynb"))
print("Validated four reproducible notebooks; no simulated execution outputs")
