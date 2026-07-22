"""Insurance pricing engine for the Meridian SME Group Health facility."""

from __future__ import annotations
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Union

import pandas as pd
from dateutil import parser as date_parser

# Workbook sheet names (as they appear in Meridian_Dummy_Rater.xlsx).
SHEET_RATE_CARD = "Rate Card"
SHEET_LOADINGS = "Loadings & Discounts"
SHEET_OPD = "OPD & Optional"
SHEET_RULES = "Rules & Eligibility"

DEFAULT_RATE_CARD_PATH = Path(__file__).resolve().parent / "Meridian_Dummy_Rater.xlsx"

MAX_COVERABLE_AGE = 80

AGE_BANDS: tuple[tuple[int, int, str], ...] = (
    (0, 17, "0-17"),
    (18, 25, "18-25"),
    (26, 35, "26-35"),
    (36, 45, "36-45"),
    (46, 55, "46-55"),
    (56, 60, "56-60"),
    (61, 65, "61-65"),
    (66, 70, "66-70"),
    (71, 75, "71-75"),
    (76, 80, "76-80"),
)

DateInput = Union[date, datetime, str]

_lazily_loaded_rate_card: "RateCardBundle | None" = None


@dataclass(frozen=True)
class RateCardBundle:
    """Parsed contents of the Meridian dummy rater workbook."""

    rate_card: pd.DataFrame
    loadings: pd.DataFrame
    opd: pd.DataFrame
    rules: pd.DataFrame
    source_path: Path


class AgeOutOfRangeError(ValueError):
    """Raised when a member's age exceeds the facility age cap."""


def _normalize_label(value: object) -> str:
    """Normalize labels for case-insensitive, punctuation-tolerant matching."""
    text = str(value).lower().strip()
    for char in ("₹", ",", "(", ")", "/", "-", "%"):
        text = text.replace(char, " ")
    return " ".join(text.split())


def _normalize_amount(value: object) -> str:
    """Extract digits-only representation for currency-style option matching."""
    return "".join(ch for ch in str(value) if ch.isdigit())


def _parse_sum_insured_label(label: object) -> int:
    """Convert a rate-card column header such as '₹300,000' to an integer."""
    digits = "".join(ch for ch in str(label) if ch.isdigit())
    if not digits:
        raise ValueError(f"Cannot parse sum insured from column header: {label!r}")
    return int(digits)


def _parse_rate_card_sheet(raw: pd.DataFrame) -> pd.DataFrame:
    """Extract the age-band × sum-insured premium matrix from the raw sheet."""
    header_row_idx = None
    for idx, row in raw.iterrows():
        first_cell = str(row.iloc[0]).strip().lower()
        if first_cell.startswith("age band"):
            header_row_idx = idx
            break

    if header_row_idx is None:
        raise ValueError(f"Could not locate rate table header in '{SHEET_RATE_CARD}' sheet.")

    header = raw.iloc[header_row_idx]
    sum_insured_cols: dict[int, int] = {}
    for col_idx in range(1, len(header)):
        label = header.iloc[col_idx]
        if pd.isna(label):
            continue
        sum_insured_cols[col_idx] = _parse_sum_insured_label(label)

    records: list[dict[str, object]] = []
    for idx in range(header_row_idx + 1, len(raw)):
        age_band = raw.iloc[idx, 0]
        if pd.isna(age_band) or not str(age_band).strip():
            break

        band_label = str(age_band).strip()
        if "-" not in band_label:
            break

        row_data: dict[str, object] = {"age_band": band_label}
        for col_idx, sum_insured in sum_insured_cols.items():
            premium = raw.iloc[idx, col_idx]
            if pd.isna(premium):
                raise ValueError(
                    f"Missing premium for age band {band_label!r} "
                    f"and sum insured {sum_insured:,}."
                )
            row_data[sum_insured] = int(premium)

        records.append(row_data)

    if not records:
        raise ValueError(f"No rate rows found in '{SHEET_RATE_CARD}' sheet.")

    matrix = pd.DataFrame(records).set_index("age_band")
    matrix.columns = [int(col) for col in matrix.columns]
    return matrix.sort_index()


def _parse_loadings_sheet(raw: pd.DataFrame) -> pd.DataFrame:
    """Extract feature/option adjustment rows from the loadings sheet."""
    header_row_idx = None
    for idx, row in raw.iterrows():
        if str(row.iloc[0]).strip().lower() == "feature":
            header_row_idx = idx
            break

    if header_row_idx is None:
        raise ValueError(f"Could not locate loadings header in '{SHEET_LOADINGS}' sheet.")

    table = raw.iloc[header_row_idx + 1 :].copy()
    table.columns = ["feature", "option", "factor"]
    table = table.dropna(subset=["feature", "option"], how="any")
    table["feature"] = table["feature"].astype(str).str.strip()
    table["option"] = table["option"].astype(str).str.strip()
    table = table[~table["factor"].astype(str).str.contains("see opd", case=False, na=False)]

    def _to_adjustment(value: object) -> float:
        if pd.isna(value):
            return 0.0
        text = str(value).strip()
        if not text:
            return 0.0
        return float(text)

    table["adjustment"] = table["factor"].map(_to_adjustment)
    return table[["feature", "option", "adjustment"]].reset_index(drop=True)


def _parse_opd_sheet(raw: pd.DataFrame) -> pd.DataFrame:
    """Extract OPD option loading rows from the OPD sheet."""
    header_row_idx = None
    for idx, row in raw.iterrows():
        first_cell = str(row.iloc[0]).strip().lower()
        if first_cell.startswith("opd annual limit"):
            header_row_idx = idx
            break

    if header_row_idx is None:
        raise ValueError(f"Could not locate OPD header in '{SHEET_OPD}' sheet.")

    table = raw.iloc[header_row_idx + 1 :].copy()
    table.columns = ["option", "loading"]
    table = table.dropna(subset=["option"], how="any")
    table["option"] = table["option"].astype(str).str.strip()

    def _to_loading(value: object) -> float:
        if pd.isna(value):
            return 0.0
        return float(str(value).strip())

    table["loading"] = table["loading"].map(_to_loading)
    return table.reset_index(drop=True)


def load_rate_card(filepath: str | Path | None = None) -> RateCardBundle:
    """Load and parse all four sheets from the Meridian rate-card workbook.

    Args:
        filepath: Path to ``Meridian_Dummy_Rater.xlsx``. Defaults to the copy
            shipped alongside this module.

    Returns:
        A ``RateCardBundle`` containing parsed ``rate_card``, ``loadings``,
        ``opd``, and ``rules`` tables.
    """
    path = Path(filepath) if filepath is not None else DEFAULT_RATE_CARD_PATH
    if not path.exists():
        raise FileNotFoundError(f"Rate card workbook not found: {path}")

    workbook = pd.ExcelFile(path, engine="openpyxl")

    required_sheets = {SHEET_RATE_CARD, SHEET_LOADINGS, SHEET_OPD, SHEET_RULES}
    missing = required_sheets - set(workbook.sheet_names)
    if missing:
        raise ValueError(f"Workbook is missing required sheet(s): {sorted(missing)}")

    raw_rate_card = pd.read_excel(workbook, sheet_name=SHEET_RATE_CARD, header=None)
    raw_loadings = pd.read_excel(workbook, sheet_name=SHEET_LOADINGS, header=None)
    raw_opd = pd.read_excel(workbook, sheet_name=SHEET_OPD, header=None)
    raw_rules = pd.read_excel(workbook, sheet_name=SHEET_RULES, header=None)

    return RateCardBundle(
        rate_card=_parse_rate_card_sheet(raw_rate_card),
        loadings=_parse_loadings_sheet(raw_loadings),
        opd=_parse_opd_sheet(raw_opd),
        rules=raw_rules,
        source_path=path.resolve(),
    )


def _resolve_rate_card(rate_card: RateCardBundle | None) -> RateCardBundle:
    """Return an explicit bundle or lazily load the default workbook once."""
    global _lazily_loaded_rate_card

    if rate_card is not None:
        return rate_card

    if _lazily_loaded_rate_card is None:
        _lazily_loaded_rate_card = load_rate_card()

    return _lazily_loaded_rate_card


def parse_date_of_birth(dob: DateInput) -> date:
    """Parse a date of birth from common string and datetime formats.

    Supports ``DD/MM/YYYY``, ``YYYY-MM-DD``, and other formats handled by
    ``dateutil.parser``.
    """
    if isinstance(dob, datetime):
        return dob.date()
    if isinstance(dob, date):
        return dob
    if isinstance(dob, str):
        text = dob.strip()
        if not text:
            raise ValueError("Date of birth cannot be empty.")
        for dayfirst in (True, False):
            try:
                return date_parser.parse(text, dayfirst=dayfirst).date()
            except (ValueError, TypeError):
                continue
        raise ValueError(f"Unable to parse date of birth: {dob!r}")
    raise TypeError(f"Unsupported date of birth type: {type(dob)!r}")


def calculate_age(dob: DateInput, reference_date: date | None = None) -> int:
    """Calculate completed age in whole years as of a reference date.

    Args:
        dob: Date of birth as ``date``, ``datetime``, or parseable string.
        reference_date: Date on which age is measured. Defaults to today.

    Returns:
        Integer age in completed years.
    """
    birth_date = parse_date_of_birth(dob)
    as_of = reference_date or date.today()

    if birth_date > as_of:
        raise ValueError("Date of birth cannot be after the reference date.")

    age = as_of.year - birth_date.year
    if (as_of.month, as_of.day) < (birth_date.month, birth_date.day):
        age -= 1
    return age


def get_age_band(age: int) -> str:
    """Map an integer age to the Meridian facility age band label.

    Args:
        age: Member age in completed years.

    Returns:
        Age-band label such as ``'26-35'``.

    Raises:
        AgeOutOfRangeError: If ``age`` exceeds 80.
        ValueError: If ``age`` is negative.
    """
    if age < 0:
        raise ValueError(f"Age cannot be negative: {age}")
    if age > MAX_COVERABLE_AGE:
        raise AgeOutOfRangeError(
            f"Age {age} exceeds the facility cap of {MAX_COVERABLE_AGE}. "
            "Members over 80 are not covered under the facility."
        )

    for lower, upper, label in AGE_BANDS:
        if lower <= age <= upper:
            return label

    raise ValueError(f"No age band configured for age {age}.")


def lookup_base_rate(
    age: int,
    sum_insured: int,
    rate_card: RateCardBundle | None = None,
) -> float:
    """Look up the annual rack premium for a single life.

    Args:
        age: Member age in completed years.
        sum_insured: Sum insured in rupees (e.g. ``300000``).
        rate_card: Optional pre-loaded rate-card bundle. When omitted, the
            default workbook beside this module is loaded.

    Returns:
        Annual rack premium in rupees.

    Raises:
        AgeOutOfRangeError: If ``age`` exceeds 80.
        ValueError: If ``sum_insured`` is not present on the rate card.
    """
    bundle = _resolve_rate_card(rate_card)
    age_band = get_age_band(age)

    if sum_insured not in bundle.rate_card.columns:
        available = ", ".join(f"{value:,}" for value in sorted(bundle.rate_card.columns))
        raise ValueError(
            f"Sum insured {sum_insured:,} is not available on the rate card. "
            f"Available values: {available}."
        )

    if age_band not in bundle.rate_card.index:
        raise ValueError(f"Age band {age_band!r} not found on the rate card.")

    return float(bundle.rate_card.loc[age_band, sum_insured])


def _match_loading_row(
    table: pd.DataFrame,
    feature: str,
    option: str,
) -> pd.Series | None:
    """Find the best matching loadings row for a feature/option pair."""
    feature_key = _normalize_label(feature)
    option_key = _normalize_label(option)

    if option_key in {"", "default"}:
        default_rows = table[
            table["feature"].map(_normalize_label).eq(feature_key)
            & table["option"].map(lambda value: "default" in _normalize_label(value))
        ]
        if not default_rows.empty:
            return default_rows.iloc[0]

    exact = table[
        table["feature"].map(_normalize_label).eq(feature_key)
        & table["option"].map(_normalize_label).eq(option_key)
    ]
    if not exact.empty:
        return exact.iloc[0]

    partial = table[
        table["feature"].map(_normalize_label).eq(feature_key)
        & table["option"].map(_normalize_label).str.contains(option_key, regex=False)
    ]
    if not partial.empty:
        return partial.iloc[0]

    reverse_partial = table[
        table["feature"].map(_normalize_label).eq(feature_key)
        & table["option"].map(lambda value: option_key in _normalize_label(value))
    ]
    if not reverse_partial.empty:
        return reverse_partial.iloc[0]

    return None


def get_loading_factor(
    feature: str,
    option: str,
    rate_card: RateCardBundle | None = None,
) -> float:
    """Return the multiplicative coverage factor for a feature/option pair.

    Workbook adjustments are stored as additive deltas (e.g. ``-0.12``,
    ``0.18``). This function converts them to multiplicative factors
    (``0.88``, ``1.18``) via ``1 + adjustment``.

    Args:
        feature: Coverage feature name, such as ``'Room Rent'``.
        option: Selected option label, such as ``'1%/2%'`` or ``'default'``.
        rate_card: Optional pre-loaded rate-card bundle.

    Returns:
        Multiplicative factor. Returns ``1.0`` when the option is not found
        or represents the default/no-change selection.
    """
    bundle = _resolve_rate_card(rate_card)
    row = _match_loading_row(bundle.loadings, feature, option)
    if row is None:
        return 1.0

    return round(1.0 + float(row["adjustment"]), 4)


def _match_opd_row(table: pd.DataFrame, option: str) -> pd.Series | None:
    """Find the best matching OPD row for an option label."""
    option_key = _normalize_label(option)
    amount_key = _normalize_amount(option)

    if option_key in {"", "default", "no opd"}:
        default_rows = table[table["option"].map(lambda value: "default" in _normalize_label(value))]
        if not default_rows.empty:
            return default_rows.iloc[0]

    if amount_key:
        amount_matches = table[
            table["option"].map(_normalize_amount).eq(amount_key)
        ]
        if not amount_matches.empty:
            return amount_matches.iloc[0]

    exact = table[table["option"].map(_normalize_label).eq(option_key)]
    if not exact.empty:
        return exact.iloc[0]

    partial = table[table["option"].map(_normalize_label).str.contains(option_key, regex=False)]
    if not partial.empty:
        return partial.iloc[0]

    reverse_partial = table[
        table["option"].map(lambda value: option_key in _normalize_label(value))
    ]
    if not reverse_partial.empty:
        return reverse_partial.iloc[0]

    return None


def get_opd_factor(option: str, rate_card: RateCardBundle | None = None) -> float:
    """Return the multiplicative OPD add-on factor for an OPD limit option.

    Args:
        option: OPD selection such as ``'No OPD'``, ``'₹5,000'``, or ``'5000'``.
        rate_card: Optional pre-loaded rate-card bundle.

    Returns:
        Multiplicative factor (``1.00``, ``1.04``, ``1.07``, or ``1.10``).

    Raises:
        ValueError: If the OPD option cannot be matched.
    """
    bundle = _resolve_rate_card(rate_card)
    row = _match_opd_row(bundle.opd, option)
    if row is None:
        raise ValueError(f"Unknown OPD option: {option!r}")

    return round(1.0 + float(row["loading"]), 2)


# ---------------------------------------------------------------------------
# Premium calculation (member, group, minimum, GST)
# ---------------------------------------------------------------------------

GST_RATE = 0.18

CONSTRUCT_MINIMUM_FLOORS: dict[str, float] = {
    "E": 30_000.0,
    "ESC": 30_000.0,
    "ESCP": 45_000.0,
}

FACILITY_MINIMUM_LIVES = 15

CONSTRUCT_RELATIONSHIPS: dict[str, frozenset[str]] = {
    "E": frozenset({"employee"}),
    "ESC": frozenset({"employee", "spouse", "child", "children", "son", "daughter"}),
    "ESCP": frozenset(
        {
            "employee",
            "spouse",
            "child",
            "children",
            "son",
            "daughter",
            "parent",
            "parents",
            "parent in law",
            "parent-in-law",
            "father",
            "mother",
            "father in law",
            "mother in law",
        }
    ),
}

CoverageOptions = dict[str, str]


def _is_opd_feature(feature: str) -> bool:
    """Return True when a coverage-options key represents the OPD add-on."""
    normalized = _normalize_label(feature)
    return normalized in {"opd", "opd cover", "opd optional", "opd add on"}


def _extract_opd_option(coverage_options: CoverageOptions) -> str | None:
    """Pull the OPD option value out of a coverage-options mapping."""
    for feature, option in coverage_options.items():
        if _is_opd_feature(feature):
            return option
    return None


def _combined_coverage_factor(
    coverage_options: CoverageOptions,
    rate_card: RateCardBundle | None = None,
) -> float:
    """Compute the product of all non-OPD coverage loading factors."""
    factor = 1.0
    for feature, option in coverage_options.items():
        if _is_opd_feature(feature):
            continue
        factor *= get_loading_factor(feature, option, rate_card=rate_card)
    return factor


def _normalize_construct(construct: str) -> str:
    """Normalize construct codes such as ``'escp'`` to ``'ESCP'``."""
    code = construct.strip().upper()
    if code not in CONSTRUCT_MINIMUM_FLOORS:
        valid = ", ".join(sorted(CONSTRUCT_MINIMUM_FLOORS))
        raise ValueError(f"Unknown construct {construct!r}. Expected one of: {valid}.")
    return code


def _normalize_relationship(value: object) -> str:
    """Normalize census relationship labels for construct filtering."""
    return _normalize_label(value)


def _relationship_allowed(relationship: object, construct: str) -> bool:
    """Return True when a member relationship is covered by the construct."""
    construct_code = _normalize_construct(construct)
    allowed = CONSTRUCT_RELATIONSHIPS[construct_code]
    return _normalize_relationship(relationship) in allowed


def _standardize_census_columns(census_df: pd.DataFrame) -> pd.DataFrame:
    """Return a census dataframe with normalized column names and data rows only."""
    if census_df.empty:
        raise ValueError("Census dataframe is empty.")

    working = census_df.copy()

    if "date_of_birth" not in working.columns and "Date of Birth" not in working.columns:
        header_row_idx = None
        for idx, row in working.iterrows():
            row_values = [str(value).strip().lower() for value in row.tolist()]
            if "date of birth" in row_values or "emp code" in row_values:
                header_row_idx = idx
                break

        if header_row_idx is not None:
            working = working.iloc[header_row_idx + 1 :].copy()
            working.columns = census_df.iloc[header_row_idx].tolist()

    working.columns = [
        str(col).strip().lower().replace(" ", "_")
        for col in working.columns
    ]

    required = {"date_of_birth", "sum_insured"}
    missing = required - set(working.columns)
    if missing:
        raise ValueError(
            "Census dataframe must include columns for date of birth and sum insured. "
            f"Missing: {sorted(missing)}."
        )

    working = working.dropna(how="all")
    working["date_of_birth"] = working["date_of_birth"].astype(str).str.strip()
    working = working[working["date_of_birth"].ne("") & working["date_of_birth"].ne("nan")]

    working["sum_insured"] = pd.to_numeric(working["sum_insured"], errors="coerce")
    working = working.dropna(subset=["sum_insured"])
    working["sum_insured"] = working["sum_insured"].astype(int)

    return working.reset_index(drop=True)


def calculate_member_premium(
    dob: DateInput,
    sum_insured: int,
    coverage_options: CoverageOptions,
    rate_card: RateCardBundle | None = None,
) -> dict[str, float]:
    """Calculate rack and adjusted premium for a single member.

    Steps:
        1. Derive age from date of birth.
        2. Look up the rack base rate for age and sum insured.
        3. Multiply by every non-OPD coverage loading factor.
        4. Multiply by the OPD factor when an OPD option is supplied.

    Args:
        dob: Member date of birth.
        sum_insured: Sum insured in rupees.
        coverage_options: Mapping of feature name to selected option, e.g.
            ``{'Room Rent': '1%/2%', 'Co-pay': '10% co-pay', 'OPD': '5000'}``.
        rate_card: Optional pre-loaded rate-card bundle.

    Returns:
        Dictionary with ``base_rate`` (rack premium) and ``final_rate``
        (after all coverage factors).
    """
    bundle = _resolve_rate_card(rate_card)
    age = calculate_age(dob)
    base_rate = lookup_base_rate(age, sum_insured, rate_card=bundle)
    final_rate = base_rate * _combined_coverage_factor(coverage_options, rate_card=bundle)

    opd_option = _extract_opd_option(coverage_options)
    if opd_option is not None:
        final_rate *= get_opd_factor(opd_option, rate_card=bundle)

    return {
        "base_rate": round(base_rate, 2),
        "final_rate": round(final_rate, 2),
    }


def calculate_group_premium(
    census_df: pd.DataFrame,
    coverage_options: CoverageOptions,
    construct: str,
    pricing_basis: str,
    policy_sum_insured: int | None = None,
    rate_card: RateCardBundle | None = None,
) -> dict[str, float | int]:
    """Calculate aggregate premiums for all eligible members in a census.

    Each row with a valid date of birth and sum insured is priced via
    ``calculate_member_premium``. Members whose relationship is outside the
    selected construct are excluded.

    Args:
        census_df: Member census with at least date of birth, sum insured, and
            relationship columns. Preamble/header rows from HRMS extracts are
            handled automatically.
        coverage_options: Group-level coverage selections applied to every member.
        construct: Facility construct code — ``'E'``, ``'ESC'``, or ``'ESCP'``.
        rate_card: Optional pre-loaded rate-card bundle.

    Returns:
        Dictionary with ``member_count``, ``base_premium`` (sum of rack rates),
        and ``net_premium`` (sum of adjusted rates).
    """
    bundle = _resolve_rate_card(rate_card)
    construct_code = _normalize_construct(construct)
    members = _standardize_census_columns(census_df)

    if pricing_basis == "Member-wise (Read from Census)":
        if "sum_insured" not in members.columns:
            raise ValueError(
            "The uploaded census does not contain a 'Sum Insured' column. "
            "Please upload a census with employee-wise Sum Insured or select Policy Level pricing."
            )

    else:
        if policy_sum_insured is None:
            raise ValueError(
            "Policy Sum Insured must be selected for Policy Level pricing."
            )

    base_total = 0.0
    net_total = 0.0
    member_count = 0

    relationship_col = "relationship" if "relationship" in members.columns else None
    if relationship_col is None and construct_code != "E":
        raise ValueError(
            "Census dataframe must include a relationship column when construct "
            f"is {construct_code}."
        )

    for _, row in members.iterrows():
        if relationship_col is not None:
            if not _relationship_allowed(row[relationship_col], construct_code):
                continue

        try:
            if pricing_basis == "Policy Level (Same Sum Insured for All Members)":
                member_sum_insured = policy_sum_insured
            else:
                member_sum_insured = int(row["sum_insured"])

            premium = calculate_member_premium(
                dob=row["date_of_birth"],
                sum_insured=member_sum_insured,
                coverage_options=coverage_options,
                rate_card=bundle,
            )

        except AgeOutOfRangeError:
            continue

        base_total += premium["base_rate"]
        net_total += premium["final_rate"]
        member_count += 1

    return {
        "member_count": member_count,
        "base_premium": round(base_total, 2),
        "net_premium": round(net_total, 2),
    }


def apply_minimum_premium(
    premium: float,
    member_count: int,
    construct: str,
    average_rack_rate: float,
) -> float:
    """Enforce the facility minimum premium floor.

    Minimum premium is the higher of:
        - the construct fixed floor (E/ESC → ₹30,000; ESCP → ₹45,000), or
        - 15 × average rack rate per life.

    Args:
        premium: Calculated net premium before the floor is applied.
        member_count: Number of priced lives (informational; reserved for future
            rules such as the 15-life facility minimum).
        construct: Facility construct code — ``'E'``, ``'ESC'``, or ``'ESCP'``.
        average_rack_rate: Mean rack rate per priced life.

    Returns:
        Adjusted premium — ``max(premium, minimum_premium)``.
    """
    _ = member_count  # Reserved for downstream eligibility checks.
    construct_code = _normalize_construct(construct)
    fixed_floor = CONSTRUCT_MINIMUM_FLOORS[construct_code]
    minimum_premium = max(fixed_floor, FACILITY_MINIMUM_LIVES * average_rack_rate)
    return round(max(premium, minimum_premium), 2)


def apply_gst(premium: float) -> dict[str, float]:
    """Apply 18% GST to a net premium.

    Args:
        premium: Net premium before tax.

    Returns:
        Dictionary with ``gst_amount`` and ``total_with_gst``.
    """
    gst_amount = round(premium * GST_RATE, 2)
    total_with_gst = round(premium + gst_amount, 2)
    return {
        "gst_amount": gst_amount,
        "total_with_gst": total_with_gst,
    }

