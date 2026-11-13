"""The GLD distribution has one model route: WBA's configured gateway."""
from usage_ledger import UsageLedger
from worldbank_gateway import WorldBankGateway

PROFILES = {"worldbank": {"id": "worldbank", "label": "World Bank MyFactory",
                          "modes": ["configured", "application", "desktop"]}}


class Gateways:
    active = "worldbank"

    def __init__(self, state):
        self.instance = WorldBankGateway(UsageLedger(state / "usage-worldbank.sqlite3"))

    def get(self, key=None):
        if key not in (None, "worldbank"):
            raise ValueError("GLD uses the configured World Bank gateway only.")
        return self.instance

    def select(self, key):
        return self.get(key)
