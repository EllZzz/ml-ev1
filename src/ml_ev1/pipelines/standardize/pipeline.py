from kedro.pipeline import Pipeline, node
from .nodes import (
    standardize_cardio, standardize_heart2020, standardize_smoking, union_harmonized
)

def create_pipeline(**_):
    return Pipeline([
        node(standardize_cardio,  ["raw_cardio","parameters"],      "cardio_std",       name="std_cardio"),
        node(standardize_heart2020, ["raw_heart","parameters"],     "heart2020_std",    name="std_heart2020"),
        node(standardize_smoking, ["raw_smoking","parameters"],     "smoking_std",      name="std_smoking"),
        node(union_harmonized,    ["cardio_std","heart2020_std","smoking_std","parameters"],
                                   "population_harmonized",         name="union_harmonized"),
    ])