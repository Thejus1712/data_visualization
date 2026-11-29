import os
import glob
import numpy as np
import pandas as pd

input_folder = r"C:\Users\Thejus\Documents\Thejus\data Visualisation\ambulance_fire_raw_data"
output_folder = os.path.join(input_folder, "gold")
os.makedirs(output_folder, exist_ok=True)


def parse_clock_timedelta(series):
    pattern = r"(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d"
    raw = series.astype("string").str.strip()
    valid = raw.str.fullmatch(pattern).fillna(False)
    return pd.to_timedelta(raw.where(valid), errors="coerce")


# ---------------------------------------------------------
# 1. BRONZE: Dynamic Folder Ingestion & Service Tagging
# ---------------------------------------------------------
all_dfs = []
for filepath in sorted(glob.glob(os.path.join(input_folder, "*.csv"))):
    filename = os.path.basename(filepath).lower()
    if "fire" in filename:
        service_name = "Fire"
    elif "ambulance" in filename or "da-" in filename:
        service_name = "Ambulance"
    else:
        continue

    df = pd.read_csv(filepath, dtype=str)
    if not {"Date", "TOC", "IA"}.issubset(df.columns):
        continue

    df_sub = pd.DataFrame({
        "RAW_ID": df["ID"].str.strip() if "ID" in df.columns else df.index.astype(str),
        "Date": df["Date"].str.strip(),
        "TOC": df["TOC"].str.strip(),
        "ORD": df["ORD"].str.strip() if "ORD" in df.columns else pd.NA,
        "MOB": df["MOB"].str.strip() if "MOB" in df.columns else pd.NA,
        "IA": df["IA"].str.strip(),
        "SERVICE_NAME": service_name,
        "SOURCE_FILE": os.path.basename(filepath)
    })
    all_dfs.append(df_sub)

df_bronze = pd.concat(all_dfs, ignore_index=True)

# ---------------------------------------------------------
# 2. SILVER: Rollover, Sequence Audit, Policy B & Dedup
# ---------------------------------------------------------
df_parsed = df_bronze.dropna(subset=["Date", "TOC", "IA"]).copy()
df_parsed["TOC_TS"] = pd.to_datetime(
    df_parsed["Date"] + " " + df_parsed["TOC"], format="%d/%m/%Y %H:%M:%S", errors="coerce"
)
df_parsed["IA_TS_RAW"] = pd.to_datetime(
    df_parsed["Date"] + " " + df_parsed["IA"], format="%d/%m/%Y %H:%M:%S", errors="coerce"
)
df_parsed = df_parsed.dropna(subset=["TOC_TS", "IA_TS_RAW"])

# Handle midnight rollovers (+1 day when IA < TOC)
df_parsed["IA_TS"] = np.where(
    df_parsed["IA_TS_RAW"] < df_parsed["TOC_TS"],
    df_parsed["IA_TS_RAW"] + pd.Timedelta(days=1),
    df_parsed["IA_TS_RAW"]
)
df_parsed["RESPONSE_INTERVAL_MIN"] = (
    (df_parsed["IA_TS"] - df_parsed["TOC_TS"]).dt.total_seconds() / 60.0
).round(2)

# Dispatch sequence contradiction check (TOC <= ORD <= MOB <= IA)
t_toc = parse_clock_timedelta(df_parsed["TOC"]).dt.total_seconds() / 60.0
t_ord = parse_clock_timedelta(df_parsed["ORD"]).dt.total_seconds() / 60.0
t_mob = parse_clock_timedelta(df_parsed["MOB"]).dt.total_seconds() / 60.0
ord_el = (t_ord - t_toc).where((t_ord - t_toc) >= 0, (t_ord - t_toc) + 1440)
mob_el = (t_mob - t_toc).where((t_mob - t_toc) >= 0, (t_mob - t_toc) + 1440)
arr_el = df_parsed["RESPONSE_INTERVAL_MIN"]

seq_ok = ~(
    (ord_el.notna() & mob_el.notna() & (ord_el > mob_el)) |
    (ord_el.notna() & (ord_el > arr_el)) |
    (mob_el.notna() & (mob_el > arr_el))
)

# Apply Policy B (0 to 180 min window, valid sequence, years >= 2020)
df_filtered = df_parsed[
    seq_ok &
    (df_parsed["RESPONSE_INTERVAL_MIN"] >= 0) &
    (df_parsed["RESPONSE_INTERVAL_MIN"] <= 180) &
    (df_parsed["TOC_TS"].dt.year >= 2020)
].copy()

# Deduplicate across repeated files in the folder
df_filtered = df_filtered.sort_values(by=["TOC_TS", "SOURCE_FILE"], ascending=[False, True])
df_silver = df_filtered.drop_duplicates(
    subset=["SERVICE_NAME", "TOC_TS", "IA_TS", "RAW_ID"], keep="first"
).copy()

# Enrich Date & 3-Hour Shift Keys
df_silver["DATE_KEY"] = df_silver["TOC_TS"].dt.strftime("%Y%m%d").astype(int)
df_silver["FULL_DATE"] = df_silver["TOC_TS"].dt.date
df_silver["YEAR"] = df_silver["TOC_TS"].dt.year
df_silver["QUARTER"] = "Q" + df_silver["TOC_TS"].dt.quarter.astype(str)
df_silver["MONTH_INDEX"] = df_silver["TOC_TS"].dt.month
df_silver["MONTH_NAME"] = df_silver["TOC_TS"].dt.strftime("%b")
df_silver["DAY_INDEX"] = df_silver["TOC_TS"].dt.day_of_week + 1
df_silver["DAY"] = df_silver["TOC_TS"].dt.day_name()
df_silver["HOUR_OF_DAY"] = df_silver["TOC_TS"].dt.hour
df_silver["TIME_BLOCK_KEY"] = (df_silver["HOUR_OF_DAY"] // 3) + 1  # 1 to 8

# ---------------------------------------------------------
# 3. GOLD: Export Fact & 3 Dimension Tables to gold/ Folder
# ---------------------------------------------------------
dim_service = (
    df_silver[["SERVICE_NAME"]]
    .drop_duplicates()
    .sort_values("SERVICE_NAME")
    .reset_index(drop=True)
)
dim_service.insert(0, "SERVICE_KEY", dim_service.index + 1)

dim_date = (
    df_silver[["DATE_KEY", "FULL_DATE", "YEAR", "QUARTER", "MONTH_INDEX", "MONTH_NAME", "DAY", "DAY_INDEX"]]
    .drop_duplicates()
    .sort_values("DATE_KEY")
    .reset_index(drop=True)
)

# Complete 8-row Time Block Dimension (ensures all 8 slots always exist)
dim_time_block = pd.DataFrame({
    "TIME_BLOCK_KEY": range(1, 9),
    "BLOCK_INDEX": [i * 3 for i in range(8)],
    "BLOCK_LABEL": [f"{i*3:02d}:00–{i*3+2:02d}:59" for i in range(8)],
    "SHIFT_PERIOD": [
        "Night", "Early Morning", "Morning Rush", "Midday",
        "Afternoon", "Evening Rush", "Late Evening", "Late Night"
    ]
})

fact_emergency_incidents = (
    df_silver.merge(dim_service, on="SERVICE_NAME", how="inner")
    .sort_values(["TOC_TS", "SERVICE_KEY"])
    .reset_index(drop=True)
)
fact_emergency_incidents["INCIDENT_ID"] = fact_emergency_incidents.index + 1
fact_emergency_incidents = fact_emergency_incidents[[
    "INCIDENT_ID", "DATE_KEY", "SERVICE_KEY", "TIME_BLOCK_KEY",
    "HOUR_OF_DAY", "RESPONSE_INTERVAL_MIN"
]]

dim_service.to_csv(os.path.join(output_folder, "dim_service.csv"), index=False)
dim_date.to_csv(os.path.join(output_folder, "dim_date.csv"), index=False)
dim_time_block.to_csv(os.path.join(output_folder, "dim_time_block.csv"), index=False)
fact_emergency_incidents.to_csv(
    os.path.join(output_folder, "fact_emergency_incidents.csv"), index=False
)

print("Gold Star Schema (1 Fact + 3 Dimensions) saved successfully to:", output_folder)