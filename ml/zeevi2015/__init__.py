"""Independent reconstruction of the Zeevi et al. (2015, Cell 163:1079) PPGR predictor.

Every rule in this package is tagged with where it comes from:

* ``[PAPER]``   stated in the main text or STAR-style methods of the Cell article.
* ``[SUPP]``    stated in the Supplemental Experimental Procedures (mmc1.pdf).
* ``[INFERRED]`` not stated; our reconstruction, chosen as the most literal reading.
* ``[EXTENSION]`` deliberately different from the original, with the reason given.

No Weizmann/DayTwo code, data or model was available or used. See
``documentation/zeevi2015/01-reverse-engineering-report.md``.
"""

from ml.zeevi2015.iauc import IaucResult, iauc_zeevi  # noqa: F401
from ml.zeevi2015.meals import MealFilterConfig, preprocess_meals  # noqa: F401

CONVENTION = "iauc-zeevi2015-recon-v1"
