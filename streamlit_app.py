# streamlit_app.py
import io
import re
import typing as T

import pandas as pd
import streamlit as st
from pyproj import Transformer, CRS

st.set_page_config(page_title="GeoTeka – AI Coordinate Converter", page_icon="🗺️", layout="centered")

st.title("🗺️ GeoTeka – AI Coordinate Converter (MVP)")
st.caption("Upload CSV/Excel → pick From/To → convert → download. Handles decimal comma & Swedish systems.")

SYSTEMS = {
    "WGS84 (lat/lon, EPSG:4326)": 4326,
    "SWEREF99 TM (EPSG:3006)": 3006,
    "SWEREF99 12 00 (EPSG:3007)": 3007,
    "SWEREF99 13 30 (EPSG:3008)": 3008,
    "SWEREF99 15 00 (EPSG:3009)": 3009,
    "SWEREF99 16 30 (EPSG:3010)": 3010,
    "SWEREF99 18 00 (EPSG:3011)": 3011,
    "SWEREF99 20 00 (EPSG:3012)": 3012,
    "SWEREF99 21 30 (EPSG:3013)": 3013,
    "SWEREF99 23 15 (EPSG:3014)": 3014,
    "SWEREF99 13 15 (EPSG:3015)": 3015,
    "SWEREF99 14 15 (EPSG:3016)": 3016,
    "SWEREF99 15 45 (EPSG:3017)": 3017,
    "SWEREF99 17 15 (EPSG:3018)": 3018,
    "RT90 2.5 gon V (EPSG:3021)": 3021,
    "ETRS89 / UTM zone 32N (EPSG:25832)": 25832,
    "ETRS89 / UTM zone 33N (EPSG:25833)": 25833,
    "ETRS89 / UTM zone 34N (EPSG:25834)": 25834,
    "WGS84 / UTM zone 32N (EPSG:32632)": 32632,
    "WGS84 / UTM zone 33N (EPSG:32633)": 32633,
    "WGS84 / UTM zone 34N (EPSG:32634)": 32634,
}

def system_label_to_epsg(label: str) -> int:
    return SYSTEMS[label]

def guess_cols(df: pd.DataFrame) -> T.Tuple[str, str]:
    cols = [c.strip() for c in df.columns]
    candidates = {
        "x": [r"^x$", r"^east", r"^e$", r"^ö$", r"^ost", r"^longitude", r"^lon", r"^long"],
        "y": [r"^y$", r"^north", r"^n$", r"^nord", r"^latitude", r"^lat", r"^bred"],
    }
    def find(patterns):
        for p in patterns:
            rx = re.compile(p, re.I)
            for c in cols:
                if rx.search(c):
                    return c
        return None

    xcol = find(candidates["x"])
    ycol = find(candidates["y"])

    if xcol is None or ycol is None:
        num_cols = [c for c in cols if pd.api.types.is_numeric_dtype(df[c])]
        if len(num_cols) >= 2:
            xcol = xcol or num_cols[0]
            ycol = ycol or num_cols[1]

    if xcol is None or ycol is None:
        if len(cols) >= 2:
            xcol = xcol or cols[0]
            ycol = ycol or cols[1]
    return xcol, ycol

def normalize_decimal(series: pd.Series) -> pd.Series:
    if series.dtype.kind in "biufc":
        return series
    return (
        series.astype(str)
        .str.replace("\u00A0", "", regex=False)
        .str.replace(" ", "", regex=False)
        .str.replace(",", ".", regex=False)
        .replace({"": None})
        .astype(float)
    )

@st.cache_resource
def get_transformer(from_epsg: int, to_epsg: int) -> Transformer:
    return Transformer.from_crs(CRS.from_epsg(from_epsg), CRS.from_epsg(to_epsg), always_xy=True)

st.subheader("1) File conversion")
uploaded = st.file_uploader("Upload a CSV or Excel file with coordinates", type=["csv", "xls", "xlsx"])

colA, colB = st.columns(2)
with colA:
    src_label = st.selectbox("From system", list(SYSTEMS.keys()), index=list(SYSTEMS.keys()).index("WGS84 (lat/lon, EPSG:4326)"))
with colB:
    dst_label = st.selectbox("To system", list(SYSTEMS.keys()), index=list(SYSTEMS.keys()).index("SWEREF99 TM (EPSG:3006)"))

if uploaded:
    name = uploaded.name.lower()
    try:
        if name.endswith(".csv"):
            try:
                df = pd.read_csv(uploaded, sep=None, engine="python")
            except Exception:
                uploaded.seek(0)
                df = pd.read_csv(uploaded, sep=";")
        else:
            df = pd.read_excel(uploaded)
    except Exception as e:
        st.error(f"Could not read file: {e}")
        st.stop()

    st.write("**Preview:**")
    st.dataframe(df.head(20), use_container_width=True)

    x_guess, y_guess = guess_cols(df)
    colX, colY = st.columns(2)
    with colX:
        xcol = st.selectbox("X / Longitude column", options=df.columns.tolist(), index=df.columns.get_indexer([x_guess])[0] if x_guess in df.columns else 0)
    with colY:
        ycol = st.selectbox("Y / Latitude column", options=df.columns.tolist(), index=df.columns.get_indexer([y_guess])[0] if y_guess in df.columns else 1)

    try:
        X = normalize_decimal(df[xcol])
        Y = normalize_decimal(df[ycol])
    except Exception as e:
        st.warning(f"Tried to normalize decimals but got: {e}. Using raw values.")
        X = pd.to_numeric(df[xcol], errors="coerce")
        Y = pd.to_numeric(df[ycol], errors="coerce")

    valid = (~X.isna()) & (~Y.isna())
    if valid.sum() == 0:
        st.error("No valid numeric coordinates found in selected columns.")
        st.stop()

    from_epsg = system_label_to_epsg(src_label)
    to_epsg = system_label_to_epsg(dst_label)
    transformer = get_transformer(from_epsg, to_epsg)

    try:
        X2, Y2 = transformer.transform(X[valid].values, Y[valid].values)
    except Exception as e:
        st.error(f"Transformation failed: {e}")
        st.stop()

    out = df.copy()
    out[f"{dst_label} X"] = pd.NA
    out[f"{dst_label} Y"] = pd.NA
    out.loc[valid, f"{dst_label} X"] = X2
    out.loc[valid, f"{dst_label} Y"] = Y2

    st.success(f"Converted {valid.sum()} rows from {src_label} → {dst_label}.")
    st.dataframe(out.head(20), use_container_width=True)

    buff = io.BytesIO()
    if name.endswith(".csv"):
        out.to_csv(buff, index=False)
        mime = "text/csv"
        filename = re.sub(r"\.csv$", "", uploaded.name, flags=re.I) + "_converted.csv"
    else:
        with pd.ExcelWriter(buff, engine="openpyxl") as writer:
            out.to_excel(writer, index=False, sheet_name="converted")
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = re.sub(r"\.(xlsx|xls)$", "", uploaded.name, flags=re.I) + "_converted.xlsx"
    st.download_button("⬇️ Download converted file", data=buff.getvalue(), file_name=filename, mime=mime)

st.divider()

st.subheader("2) Quick single-point conversion")
c1, c2 = st.columns(2)
with c1:
    src_label_sp = st.selectbox("From", list(SYSTEMS.keys()), key="sp_from", index=list(SYSTEMS.keys()).index("WGS84 (lat/lon, EPSG:4326)"))
with c2:
    dst_label_sp = st.selectbox("To", list(SYSTEMS.keys()), key="sp_to", index=list(SYSTEMS.keys()).index("SWEREF99 TM (EPSG:3006)"))

help_txt = "Enter X then Y (for WGS84 use Longitude, Latitude). Decimal comma OK."
sp_x = st.text_input("X (or Longitude)", value="18.063", help=help_txt)
sp_y = st.text_input("Y (or Latitude)", value="59.334", help=help_txt)

if st.button("Convert point"):
    try:
        x_val = float(str(sp_x).replace(" ", "").replace(",", "."))
        y_val = float(str(sp_y).replace(" ", "").replace(",", "."))
        transformer_sp = get_transformer(system_label_to_epsg(src_label_sp), system_label_to_epsg(dst_label_sp))
        Xp, Yp = transformer_sp.transform(x_val, y_val)
        st.success(f"Result: X = {Xp:.6f}, Y = {Yp:.6f}")
    except Exception as e:
        st.error(f"Failed to convert point: {e}")

st.divider()
with st.expander("📄 Sample template (download)"):
    sample = pd.DataFrame(
        {"longitude": [18.063, 18.070], "latitude": [59.334, 59.330], "name": ["Stockholm-1", "Stockholm-2"]}
    )
    csv_bytes = sample.to_csv(index=False).encode("utf-8")
    st.download_button("Download CSV template", data=csv_bytes, file_name="geoteka_template.csv", mime="text/csv")
st.caption("Tip: For WGS84 use longitude=X and latitude=Y; for projected systems use Easting=X and Northing=Y.")
