from typing import Any, Dict, List
import logging

import pandas as pd

logger = logging.getLogger(__name__)

CANON = [
    "dataset_origin", "age_years", "age_cat", "sex",
    "height_cm", "weight_kg", "bmi",
    "sbp", "dbp",
    "chol_total", "hdl", "ldl", "triglycerides",
    "glucose_mgdl", "glucose_cat",
    "smoke_status", "smoke_any", "smoke_status_3lvl",
    "alcohol_use", "physical_activity",
    "target_cvd", "target_source",
]


# utilidades internas

def _ensure(df: pd.DataFrame, cols: List[str]) -> pd.DataFrame:
    """Garantiza columnas, orden y dtypes anulables + strings para texto."""
    for c in cols:
        if c not in df.columns:
            df[c] = pd.NA
    out = df[cols].convert_dtypes()  
    # Normaliza texto a StringDtype explícito
    for txt in ("dataset_origin", "sex", "smoke_status", "smoke_status_3lvl", "glucose_cat", "age_cat", "target_source"):
        if txt in out.columns:
            out[txt] = out[txt].astype("string")
    return out


def _safe_bmi(h_cm: pd.Series, w_kg: pd.Series) -> pd.Series:
    """Calcula BMI de forma robusta (cm→m), enmascarando valores no plausibles."""
    h = pd.to_numeric(h_cm, errors="coerce")
    w = pd.to_numeric(w_kg, errors="coerce")
    h = h.mask(h <= 0)      # evita 0/negativos
    w = w.mask(w <= 0)
    return w / (h / 100.0) ** 2


def _normalize_bp(df: pd.DataFrame) -> None:
    """Si DBP > SBP, intercambia (caso frecuente de columnas invertidas). In-place."""
    if "sbp" not in df or "dbp" not in df:
        return
    mask = df["dbp"].notna() & df["sbp"].notna() & (df["dbp"] > df["sbp"])
    if mask.any():
        sbp_old = df.loc[mask, "sbp"].copy()
        df.loc[mask, "sbp"] = df.loc[mask, "dbp"]
        df.loc[mask, "dbp"] = sbp_old
        logger.info("Se normalizaron %d filas con SBP/DBP invertidos.", int(mask.sum()))


def _check_ranges(df: pd.DataFrame, strict: bool = True) -> None:
    """Valida rangos razonables de PA y alerta/lanza según 'strict'."""
    if "sbp" not in df or "dbp" not in df:
        return
    s, d = df["sbp"], df["dbp"]
    bad = (s.notna() & ~s.between(60, 280)) | (d.notna() & ~d.between(30, 180))
    n_bad = int(bad.sum())
    if n_bad:
        msg = f"Presiones fuera de rango razonable: {n_bad} filas."
        if strict:
            raise ValueError(msg)
        logger.warning(msg)


# nodos de estandarización

def standardize_cardio(df: pd.DataFrame, params: Dict[str, Any]) -> pd.DataFrame:
    """
    Estandariza el dataset 'cardio':
    - age en días → age_years
    - gender mapeado por parameters.mappings.gender_cardio (no se asume 1/2)
    - BMI robusto si no viene
    - SBP/DBP desde ap_hi/ap_lo
    - glucosa y colesterol son CATEGORÍAS en este dataset: no inventa mg/dL
    - smoke_any derivado de smoke 0/1
    """
    m = params.get("mappings", {})

    out = pd.DataFrame()
    out["dataset_origin"] = "cardio"
    out["age_years"] = df.get("age_years", pd.to_numeric(df["age"], errors="coerce") / 365.25)
    out["age_cat"] = pd.NA

    # Sexo: mapea si hay mapping; salida string canónica
    out["sex"] = (
        df["gender"]
        .map(m.get("gender_cardio", {}))
        .fillna(df["gender"])
        .astype("string")
        .str.strip()
        .str.lower()
        .map({"male": "male", "m": "male", "2": "male",
              "female": "female", "f": "female", "1": "female"})
        .fillna("unknown")
    )

    out["height_cm"] = pd.to_numeric(df["height"], errors="coerce")
    out["weight_kg"] = pd.to_numeric(df["weight"], errors="coerce")
    out["bmi"] = df.get("bmi", _safe_bmi(out["height_cm"], out["weight_kg"]))

    out["sbp"] = pd.to_numeric(df["ap_hi"], errors="coerce")
    out["dbp"] = pd.to_numeric(df["ap_lo"], errors="coerce")

    # Este dataset trae categorías (1–3); no generamos mg/dL ficticios
    out["chol_total"] = pd.NA
    out["hdl"] = pd.NA
    out["ldl"] = pd.NA
    out["triglycerides"] = pd.NA
    out["glucose_mgdl"] = pd.NA
    out["glucose_cat"] = (
        df["gluc"]
        .map(m.get("gluc_cardio", {}))
        .fillna(df["gluc"].astype("string"))
    )

    # Tabaquismo / alcohol / actividad
    out["smoke_status"] = df["smoke"].map({0: "no", 1: "yes"}).astype("string").fillna("unknown")
    out["smoke_any"] = df["smoke"].map({0: False, 1: True}).astype("boolean")
    out["smoke_status_3lvl"] = pd.NA  # cardio no distingue ex/current
    out["alcohol_use"] = pd.to_numeric(df["alco"], errors="coerce")
    out["physical_activity"] = pd.to_numeric(df["active"], errors="coerce")

    out["target_cvd"] = pd.to_numeric(df["cardio"], errors="coerce")
    out["target_source"] = "cardio"

    out = _ensure(out, CANON)
    _normalize_bp(out)
    _check_ranges(out, strict=params.get("validation", {}).get("strict", True))
    return out


def standardize_heart2020(df: pd.DataFrame, params: Dict[str, Any]) -> pd.DataFrame:
    """
    Estandariza 'heart_2020_cleaned':
    - AgeCategory textual → se mantiene en age_cat
    - Sex mapeado por parameters.mappings.sex_heart si existe
    - BMI numérico; no hay SBP/DBP ni labs
    - Smoking es Yes/No: produce smoke_status ('yes'/'no') y smoke_any (bool)
    - target_cvd desde HeartDisease (Yes/No)
    """
    m = params.get("mappings", {})
    yes_no = m.get("yes_no", {"Yes": 1, "No": 0})

    out = pd.DataFrame()
    out["dataset_origin"] = "heart2020"
    out["age_years"] = pd.NA
    out["age_cat"] = df["AgeCategory"].astype("string")

    out["sex"] = (
        df["Sex"].map(m.get("sex_heart", {})).fillna(df["Sex"]).astype("string").str.strip().str.lower()
    )

    out["height_cm"] = pd.NA
    out["weight_kg"] = pd.NA
    out["bmi"] = pd.to_numeric(df["BMI"], errors="coerce")
    out["sbp"] = pd.NA
    out["dbp"] = pd.NA

    # No hay labs en BRFSS 2020
    out["chol_total"] = pd.NA
    out["hdl"] = pd.NA
    out["ldl"] = pd.NA
    out["triglycerides"] = pd.NA
    out["glucose_mgdl"] = pd.NA
    out["glucose_cat"] = pd.NA

    out["smoke_status"] = df["Smoking"].map({"Yes": "yes", "No": "no"}).astype("string")
    out["smoke_any"] = df["Smoking"].map({"Yes": True, "No": False}).astype("boolean")
    out["smoke_status_3lvl"] = pd.NA  # este dataset no distingue ex/current
    out["alcohol_use"] = df["AlcoholDrinking"].map(yes_no).convert_dtypes()
    out["physical_activity"] = df["PhysicalActivity"].map(yes_no).convert_dtypes()

    out["target_cvd"] = df["HeartDisease"].map(yes_no).convert_dtypes()
    out["target_source"] = "heart2020"

    out = _ensure(out, CANON)
    # No hay PA aquí; no se normaliza
    return out


def standardize_smoking(df: pd.DataFrame, params: Dict[str, Any]) -> pd.DataFrame:
    """
    Estandariza 'smoking_driking_dataset_Ver01':
    - Tiene SBP/DBP y labs (tot_chole/HDL/LDL/triglyceride/BLDS)
    - age ya en años
    - SMK_stat_type_cd se mapea por parameters.mappings.smk_stat → 3 niveles
      y además se deriva smoke_any (bool)
    - DRK_YN (Y/N) → alcohol_use por parameters.mappings.drk_yn (por defecto {Y:1, N:0})
    """
    m = params.get("mappings", {})
    drk_map = m.get("drk_yn", {"Y": 1, "N": 0})

    out = pd.DataFrame()
    out["dataset_origin"] = "smoking"
    out["age_years"] = pd.to_numeric(df["age"], errors="coerce")
    out["age_cat"] = pd.NA
    out["sex"] = df["sex"].astype("string")

    out["height_cm"] = pd.to_numeric(df["height"], errors="coerce")
    out["weight_kg"] = pd.to_numeric(df["weight"], errors="coerce")
    out["bmi"] = _safe_bmi(out["height_cm"], out["weight_kg"])

    out["sbp"] = pd.to_numeric(df["SBP"], errors="coerce")
    out["dbp"] = pd.to_numeric(df["DBP"], errors="coerce")

    out["chol_total"] = pd.to_numeric(df["tot_chole"], errors="coerce")
    out["hdl"] = pd.to_numeric(df["HDL_chole"], errors="coerce")
    out["ldl"] = pd.to_numeric(df["LDL_chole"], errors="coerce")
    out["triglycerides"] = pd.to_numeric(df["triglyceride"], errors="coerce")
    out["glucose_mgdl"] = pd.to_numeric(df["BLDS"], errors="coerce")
    out["glucose_cat"] = pd.NA  # aquí viene en mg/dL, no categórica

    out["smoke_status_3lvl"] = (
        df["SMK_stat_type_cd"].map(m.get("smk_stat", {})).fillna(df["SMK_stat_type_cd"].astype("string"))
    )
    out["smoke_status"] = out["smoke_status_3lvl"]  # si deseas conservar sólo 'current/ex/never'
    out["smoke_any"] = out["smoke_status_3lvl"].map({"current": True, "ex": True, "never": False}).astype("boolean")

    out["alcohol_use"] = df["DRK_YN"].map(drk_map).convert_dtypes()
    out["physical_activity"] = pd.NA

    out["target_cvd"] = pd.NA
    out["target_source"] = pd.NA

    out = _ensure(out, CANON)
    _normalize_bp(out)
    _check_ranges(out, strict=params.get("validation", {}).get("strict", True))
    return out


def union_harmonized(
    cardio_std: pd.DataFrame,
    heart_std: pd.DataFrame,
    smoking_std: pd.DataFrame,
    params: Dict[str, Any],
) -> pd.DataFrame:
    """
    Alinea columnas (reindex) y apila (concat) preservando dtypes anulables.
    """
    cols = params.get("std_schema", {}).get("columns", CANON)
    frames = [
        cardio_std.reindex(columns=cols),
        heart_std.reindex(columns=cols),
        smoking_std.reindex(columns=cols),
    ]
    out = pd.concat(frames, ignore_index=True)
    return out.convert_dtypes()
