import json
from importlib.resources import files

from ryan_tuflow.processors.tuflow import POProcessor

if POProcessor.__name__ != "POProcessor":
    message = "Base API check failed"
    raise SystemExit(message)

# Run only this project's reviewed example from the isolated candidate wheel.
recipes = json.loads(files("ryan_tuflow").joinpath("capabilities.json").read_text(encoding="utf-8"))
(recipe,) = recipes
if recipe["id"] != "tuflow.parse_run":
    message = "Unexpected installed recipe"
    raise SystemExit(message)
exec(recipe["example"], {})  # noqa: S102 - trusted wheel smoke test only
