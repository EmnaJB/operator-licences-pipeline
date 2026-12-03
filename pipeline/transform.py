"""TRANSFORM: parse the CSV, validate it, and clean it. Any problem raises an error (fail loudly)."""
import io

import pandas as pd

EXPECTED_COLUMNS = [
    "GeographicRegion", "LicenceNumber", "LicenceType", "OperatorName", "OperatorType",
    "CorrespondenceAddress", "OCAddress", "TransportManager", "NumberOfVehiclesAuthorised",
    "NumberOfTrailersAuthorised", "VehiclesSpecified", "TrailersSpecified", "DirectorOrPartner",
    "LicenceStatus", "ContinuationDate", "CompanyRegNumber",
]
NUMERIC_COLUMNS = ["NumberOfVehiclesAuthorised", "NumberOfTrailersAuthorised",
                   "VehiclesSpecified", "TrailersSpecified"]

# Python-friendly column names in the database
RENAME = {
    "GeographicRegion": "geographic_region", "LicenceNumber": "licence_number",
    "LicenceType": "licence_type", "OperatorName": "operator_name", "OperatorType": "operator_type",
    "CorrespondenceAddress": "correspondence_address", "OCAddress": "oc_address",
    "TransportManager": "transport_manager",
    "NumberOfVehiclesAuthorised": "vehicles_authorised", "NumberOfTrailersAuthorised": "trailers_authorised",
    "VehiclesSpecified": "vehicles_specified", "TrailersSpecified": "trailers_specified",
    "DirectorOrPartner": "director_or_partner", "LicenceStatus": "licence_status",
    "ContinuationDate": "continuation_date", "CompanyRegNumber": "company_reg_number",
}


class DataValidationError(Exception):
    """Raised when the source data does not look like we expect."""


def parse_csv(content: bytes) -> pd.DataFrame:
    for encoding in ("utf-8-sig", "cp1252"):     # government CSVs are sometimes not UTF-8
        try:
            return pd.read_csv(io.BytesIO(content), dtype=str, encoding=encoding, keep_default_na=False)
        except UnicodeDecodeError:
            continue
    raise DataValidationError("Could not decode CSV")


def validate(df: pd.DataFrame, file_name: str) -> None:
    df.columns = [c.strip() for c in df.columns]
    missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
    if missing:                                                    # SHAPE
        raise DataValidationError(f"{file_name}: missing columns {missing} (source schema changed?)")
    if len(df) == 0:                                               # SIZE
        raise DataValidationError(f"{file_name}: file has no rows")
    if (df["LicenceNumber"].str.strip() == "").any():              # SENSE
        raise DataValidationError(f"{file_name}: rows without a licence number")
    for col in NUMERIC_COLUMNS:
        values = pd.to_numeric(df[col].replace("", "0"), errors="coerce")
        if values.isna().any() or (values < 0).any():
            raise DataValidationError(f"{file_name}: non-numeric or negative values in {col}")


def clean(df: pd.DataFrame, file_name: str, release_sha256: str) -> pd.DataFrame:
    df = df[EXPECTED_COLUMNS].copy()
    for col in df.columns:
        df[col] = df[col].str.strip()
    for col in NUMERIC_COLUMNS:
        df[col] = pd.to_numeric(df[col].replace("", "0")).astype(int)
    df = df.rename(columns=RENAME)
    df["source_file"] = file_name
    df["release_sha256"] = release_sha256
    return df


def transform(content: bytes, file_name: str, release_sha256: str) -> pd.DataFrame:
    df = parse_csv(content)
    validate(df, file_name)
    return clean(df, file_name, release_sha256)
