import argparse
import json

from app.database.session import SessionLocal
from app.nutrition.swiss import import_workbook

parser = argparse.ArgumentParser()
parser.add_argument("workbook")
parser.add_argument("--version", required=True)
parser.add_argument("--mapping", required=True)
args = parser.parse_args()
mapping = json.load(open(args.mapping))
with SessionLocal() as db:
    report = import_workbook(db, args.workbook, args.version, **mapping)
    db.commit()
    print(json.dumps(report))
