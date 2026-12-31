import json
from importlib import import_module
from importlib.resources import files
from typing import TypedDict, cast

from ryan_tuflow.processors.tuflow import POProcessor

if POProcessor.__name__ != "POProcessor":
    message = "Base API check failed"
    raise SystemExit(message)


class Recipe(TypedDict):
    id: str
    module: str
    function: str
    example: str


# Run only this project's reviewed examples from the isolated candidate wheel.
catalogue_path = files("ryan_tuflow").joinpath("capabilities.json")
recipes = cast("list[Recipe]", json.loads(catalogue_path.read_text(encoding="utf-8")))
expected = {
    "tuflow.parse_run",
    "tuflow.read_pomm_peak",
    "tuflow.review_peak_population",
    "tuflow.result_type",
    "tuflow.load_result_units",
}
if len(recipes) != len(expected) or {recipe["id"] for recipe in recipes} != expected:
    message = "Unexpected installed recipes"
    raise SystemExit(message)

for recipe in recipes:
    if not callable(getattr(import_module(recipe["module"]), recipe["function"])):
        message = f"{recipe['id']}: catalogue entry point must be callable"
        raise SystemExit(message)
    exec(compile(recipe["example"], recipe["id"], "exec"), {})  # noqa: S102
