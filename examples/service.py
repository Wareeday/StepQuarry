import os
from stepquarry import Budget, Policy, RuntimeConfig
from stepquarry.server import create_app
from .quickstart import invoices

app = create_app({"invoices": (invoices, Policy(("extract",)), Budget())},
                 os.environ["SQ_TOKEN"], RuntimeConfig(os.getenv("SQ_DB", "stepquarry.db")))
