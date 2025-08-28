# app.py — CVAT Duplicate Upload Checker (Streamlit)
# ------------------------------------------------------------
# Features
# - Load one or more CVAT annotation exports (XML "CVAT for video 1.x" or JSON where
#   file names exist) and build an index of already-uploaded media names.
# - Extract and store the *relative path after the drive* from <meta><project><tasks><task><name>
#   e.g., "D:\\Credit\\2023\\...\\1.mp4" → "Credit\\2023\\...\\1.mp4" (handles quotes too).
# - Check new videos by either:
#     1) robust **filename-only** matching (default), or
#     2) **relative path after drive** (paste/upload a list of full paths).
# - Save/load index catalog (CSV/JSON). Download a CSV report of results.
#
# How to run
#   1) pip install streamlit pandas
#   2) python -m streamlit run app.py
#
# Notes
# - Browsers don't expose local absolute paths for uploaded files. For **relative-path** matching,
#   provide full paths via the text box or a TXT/CSV. Filename-only matching works with normal uploads.
# - Matching is case-insensitive. Windows and forward slashes are normalized.
# ------------------------------------------------------------

import io
import json
import os
import re
import zipfile
from typing import Iterable, List

import pandas as pd
import streamlit as st # type: ignore
import xml.etree.ElementTree as ET

# ------------- Helpers ------------- #
SEP_CLEAN_RX = re.compile(r"[\s_\-()]+")        # for filename-only canonicalization
BACKSLASH_RUN_RX = re.compile(r"\\+")           # collapse multiple backslashes


def strip_quotes(s: str) -> str:
    """Remove surrounding quotes or stray quote characters."""
    if s is None:
        return ""
    s = str(s).strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        return s[1:-1]
    return s.strip('\"\'')


def canonicalize_filename_only(path_or_name: str) -> str:
    """Canonicalize using *filename only* (no folders):
    - lowercase
    - drop folders
    - drop extension
    - remove spaces/underscores/dashes/parentheses
    """
    if path_or_name is None:
        return ""
    name = os.path.basename(str(path_or_name).replace("\\", "/").strip())
    if "." in name:
        name = name.rsplit(".", 1)[0]
    name = SEP_CLEAN_RX.sub("", name.lower())
    return name


def relative_after_drive(full_path: str) -> str:
    """Extract portion after drive or UNC share.
    Examples:
      '"D:\\Credit\\2023\\...\\file.mp4"' -> 'Credit\\2023\\...\\file.mp4'
      'D:/Credit/2023/..'                 -> 'Credit\\2023\\..'
      '\\server\\share\\dir\\file.mp4'  -> 'dir\\file.mp4'
      'file.mp4'                          -> ''  (no folders to keep)
    """
    if not full_path:
        return ""
    s = strip_quotes(str(full_path)).replace('/', '\\')
    s = BACKSLASH_RUN_RX.sub(r'\\', s)  # collapse multiple backslashes

    # Drive-letter paths, e.g. C:\foo\bar
    m = re.match(r'^[A-Za-z]:\\(.+)$', s)
    if m:
        return m.group(1)

    # UNC paths: \\server\share\rest -> capture after the share
    m = re.match(r'^\\\\[^\\]+\\[^\\]+\\(.+)$', s)
    if m:
        return m.group(1)

    # Already relative or unknown form: strip leading slashes
    return s.lstrip('\\/')


def normalize_relpath(rel: str) -> str:
    """Normalize a relative path for matching: lowercased, backslashes collapsed."""
    if not rel:
        return ""
    rel = strip_quotes(rel).replace('/', '\\')
    rel = BACKSLASH_RUN_RX.sub(r'\\', rel)
    return rel.lower()


def _unique_nonempty(seq: Iterable[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for s in seq:
        if not s:
            continue
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


# ---- CVAT XML parsing ---- #

def index_from_cvat_xml_bytes(xml_bytes: bytes, source_file: str) -> pd.DataFrame:
    tree = ET.parse(io.BytesIO(xml_bytes))
    root = tree.getroot()

    # 1) <source> usually holds the media basename for video tasks
    src_nodes = root.findall(".//source")
    sources = [n.text or "" for n in src_nodes]

    # 2) <meta><project><tasks><task><name> often contains full local path (quoted)
    task_name_nodes = root.findall(".//meta//project//tasks//task//name")
    sources += [n.text or "" for n in task_name_nodes]

    # 3) Fallback older location
    task_name_nodes2 = root.findall(".//meta//task//name")
    sources += [n.text or "" for n in task_name_nodes2]

    candidates = _unique_nonempty(sources)

    if not candidates:
        return pd.DataFrame(columns=[
            "source_file", "raw_name", "base_name", "ext", "canonical_file",
            "rel_after_drive", "rel_norm"
        ])

    rows = []
    for raw in candidates:
        base = os.path.basename(str(raw).replace("\\", "/"))
        ext = base.rsplit(".", 1)[1].lower() if "." in base else ""
        rel = relative_after_drive(str(raw))
        rows.append({
            "source_file": source_file,
            "raw_name": raw,
            "base_name": base,
            "ext": ext,
            "canonical_file": canonicalize_filename_only(str(raw)),
            "rel_after_drive": rel,
            "rel_norm": normalize_relpath(rel),
        })
    df = pd.DataFrame(rows)
    # Keep one row per rel_norm when available, otherwise by canonical_file
    df = df.sort_values(["rel_norm", "canonical_file"]).drop_duplicates(
        subset=["rel_norm", "canonical_file"], keep="first"
    )
    return df


# ---- JSON parsing ---- #

def _deep_file_names(obj) -> List[str]:
    hits: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "file_name" and isinstance(v, (str, int, float)):
                hits.append(str(v))
            hits.extend(_deep_file_names(v))
    elif isinstance(obj, list):
        for item in obj:
            hits.extend(_deep_file_names(item))
    return hits


def index_from_json_bytes(json_bytes: bytes, source_file: str) -> pd.DataFrame:
    data = json.loads(json_bytes.decode("utf-8", errors="ignore"))

    candidates: List[str] = []
    if isinstance(data, dict) and "images" in data and isinstance(data["images"], list):
        for im in data["images"]:
            if isinstance(im, dict) and "file_name" in im and isinstance(im["file_name"], (str, int, float)):
                candidates.append(str(im["file_name"]))

    candidates.extend(_deep_file_names(data))
    candidates = _unique_nonempty(candidates)

    if not candidates:
        return pd.DataFrame(columns=[
            "source_file", "raw_name", "base_name", "ext", "canonical_file",
            "rel_after_drive", "rel_norm"
        ])

    rows = []
    for raw in candidates:
        base = os.path.basename(str(raw).replace("\\", "/"))
        ext = base.rsplit(".", 1)[1].lower() if "." in base else ""
        rel = relative_after_drive(str(raw))
        rows.append({
            "source_file": source_file,
            "raw_name": raw,
            "base_name": base,
            "ext": ext,
            "canonical_file": canonicalize_filename_only(str(raw)),
            "rel_after_drive": rel,
            "rel_norm": normalize_relpath(rel),
        })
    df = pd.DataFrame(rows)
    df = df.sort_values(["rel_norm", "canonical_file"]).drop_duplicates(
        subset=["rel_norm", "canonical_file"], keep="first"
    )
    return df


# ---- Build index from uploaded annotation files ---- #

def build_index_from_uploads(files) -> pd.DataFrame:
    all_frames = []
    for f in files or []:
        name = f.name
        data = f.read()
        ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""

        if ext == "zip":
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                for zi in zf.infolist():
                    zname = zi.filename
                    if zname.lower().endswith(".xml"):
                        all_frames.append(index_from_cvat_xml_bytes(zf.read(zi), f"{name}:{zname}"))
                    elif zname.lower().endswith(".json"):
                        all_frames.append(index_from_json_bytes(zf.read(zi), f"{name}:{zname}"))
            continue

        if ext == "xml":
            all_frames.append(index_from_cvat_xml_bytes(data, name))
        elif ext == "json":
            all_frames.append(index_from_json_bytes(data, name))
        else:
            # unknown, skip
            continue

    if not all_frames:
        return pd.DataFrame(columns=[
            "canonical_file", "source_file", "raw_name", "base_name", "ext",
            "rel_after_drive", "rel_norm"
        ])

    idx = pd.concat(all_frames, ignore_index=True)

    # Merge duplicates by rel_norm (preferred) then canonical_file
    idx = (
        idx.groupby(["rel_norm", "canonical_file"], as_index=False)
           .agg({
               "source_file": lambda s: "; ".join(sorted(set([x for x in s if x]))),
               "raw_name": "first",
               "base_name": "first",
               "ext": "first",
               "rel_after_drive": "first",
           })
    )
    return idx


# ---- Candidate builders ---- #

def candidates_from_uploaded_files(files) -> pd.DataFrame:
    """Build candidate rows from uploaded video files. (No rel path available via browser.)"""
    if not files:
        return pd.DataFrame(columns=["candidate_name", "size_MB", "ext", "canonical_file", "candidate_rel", "rel_norm"])
    rows = []
    for f in files:
        name = f.name
        size = getattr(f, "size", None)
        size_mb = round(size / (1024 ** 2), 2) if size is not None else None
        ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
        rows.append({
            "candidate_name": name,
            "size_MB": size_mb,
            "ext": ext,
            "canonical_file": canonicalize_filename_only(name),
            "candidate_rel": "",
            "rel_norm": "",
        })
    return pd.DataFrame(rows)


def parse_paths_text(text: str) -> List[str]:
    lines = []
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if ln:
            lines.append(ln)
    return lines


def candidates_from_paths(paths: List[str]) -> pd.DataFrame:
    if not paths:
        return pd.DataFrame(columns=["candidate_name", "candidate_rel", "canonical_file", "rel_norm", "size_MB", "ext"])  # minimal
    rows = []
    for p in paths:
        rel = relative_after_drive(p)
        rows.append({
            "candidate_name": os.path.basename(strip_quotes(p)),
            "candidate_rel": rel,
            "canonical_file": canonicalize_filename_only(p),
            "rel_norm": normalize_relpath(rel),
            "size_MB": "",
            "ext": os.path.basename(p).lower().rsplit(".", 1)[-1] if "." in os.path.basename(p) else "",
        })
    return pd.DataFrame(rows)


# ---- Comparator ---- #

def compare_candidates(cands: pd.DataFrame, index_df: pd.DataFrame, mode: str) -> pd.DataFrame:
    if cands.empty:
        return pd.DataFrame()

    if index_df.empty:
        out = cands.copy()
        out["in_index"] = False
        out["matched_sources"] = ""
        out["example_index_name"] = ""
        out["index_rel_after_drive"] = ""
        out["match_mode"] = mode
        return out

    if mode == "relative":
        left = cands[cands["rel_norm"].astype(bool)].copy()
        if left.empty:
            out = cands.copy()
            out["in_index"] = False
            out["matched_sources"] = ""
            out["example_index_name"] = ""
            out["index_rel_after_drive"] = ""
            out["match_mode"] = mode
            return out

        j = left.merge(
            index_df[["rel_norm", "source_file", "raw_name", "rel_after_drive"]]
                    .groupby("rel_norm", as_index=False)
                    .agg(matched_sources=("source_file", lambda s: "; ".join(sorted(set(s)))),
                         example_index_name=("raw_name", "first"),
                         index_rel_after_drive=("rel_after_drive", "first")),
            how="left", on="rel_norm"
        )
        j["in_index"] = j["matched_sources"].notna()
        j.fillna({"matched_sources": "", "example_index_name": "", "index_rel_after_drive": ""}, inplace=True)
        j["match_mode"] = mode

        # Bring back any rows that lacked rel_norm
        missing = cands[~cands.index.isin(j.index)].copy()
        if not missing.empty:
            missing["in_index"] = False
            missing["matched_sources"] = ""
            missing["example_index_name"] = ""
            missing["index_rel_after_drive"] = ""
            missing["match_mode"] = mode
            j = pd.concat([j, missing], ignore_index=True)

    else:  # filename-only
        j = cands.merge(
            index_df[["canonical_file", "source_file", "raw_name", "rel_after_drive"]]
                    .groupby("canonical_file", as_index=False)
                    .agg(matched_sources=("source_file", lambda s: "; ".join(sorted(set(s)))),
                         example_index_name=("raw_name", "first"),
                         index_rel_after_drive=("rel_after_drive", "first")),
            how="left", on="canonical_file"
        )
        j["in_index"] = j["matched_sources"].notna()
        j.fillna({"matched_sources": "", "example_index_name": "", "index_rel_after_drive": ""}, inplace=True)
        j["match_mode"] = mode

    # Order duplicates first
    j = j.sort_values(["in_index", "candidate_name"], ascending=[False, True])
    return j


# ------------- Streamlit UI ------------- #

st.set_page_config(page_title="CVAT Duplicate Upload Checker", layout="wide")

st.title("CVAT Duplicate Upload Checker")

with st.expander("How this works", expanded=False):
    st.markdown(
        """
        **Workflow**
        1. Export annotations from CVAT (for video tasks, use **XML → CVAT for video 1.x**).
        2. Upload one or more annotation files below to build the **index**.
        3. Choose a **match mode**: *Filename only* (works with standard uploads) or *Relative path after drive* (requires providing candidate paths).
        4. Add the **candidate videos**:
           - Use the regular uploader (filename-only), *and/or*
           - Paste or upload a TXT/CSV list of file paths (for relative-path matching).
        5. Click **Check** and download the results if needed.

        **Relative path extraction**: from entries like `"D:\\Credit\\2023\\08082023-08112023\\23  08  08  13  00\\1.mp4"` we store
        `Credit\\2023\\08082023-08112023\\23  08  08  13  00\\1.mp4`.
        """
    )

left, right = st.columns([1, 2])

with left:
    st.subheader("1) Load CVAT annotation export(s)")
    ann_files = st.file_uploader(
        "Upload XML/JSON or a ZIP containing them",
        type=["xml", "json", "zip"], accept_multiple_files=True,
        help="For video tasks, 'CVAT for video 1.x' XML includes <source> and often full paths under <meta><project><tasks><task><name>."
    )
    build_btn = st.button("Build / Extend Index", type="primary")

    st.divider()

    st.subheader("2) Load or Save catalog (optional)")
    load_catalog_file = st.file_uploader("Load saved catalog (CSV/JSON)", type=["csv", "json"], accept_multiple_files=False)
    save_catalog_as = st.selectbox("Save current index as", ["CSV", "JSON"], index=0)

    st.divider()

    st.subheader("3) Candidate videos to check")
    cand_files = st.file_uploader(
        "Upload candidate video files (filename-only mode)",
        type=["mp4", "mov", "avi", "mkv", "m4v", "wmv"], accept_multiple_files=True
    )

    st.caption("For relative-path matching, provide paths below (one per line or a TXT/CSV file).")
    cand_paths_file = st.file_uploader("Optional: upload TXT/CSV of full paths", type=["txt", "csv"], accept_multiple_files=False)
    cand_paths_text = st.text_area("...or paste full paths here", height=120, placeholder="D:\\Credit\\2023\\0808....\\1.mp4\nD:\\Credit\\2023\\0811....\\8.mp4")

    match_mode = st.radio("Match on", ["Filename only", "Relative path after drive"], index=0)

    run_check = st.button("Check for duplicates")

with right:
    # Session state for index
    if "index_df" not in st.session_state:
        st.session_state.index_df = pd.DataFrame(columns=[
            "canonical_file", "source_file", "raw_name", "base_name", "ext",
            "rel_after_drive", "rel_norm"
        ])

    # Build/extend index from uploaded annotations
    if build_btn and ann_files:
        new_idx = build_index_from_uploads(ann_files)
        if new_idx.empty:
            st.warning("No media names were found in the uploaded files.")
        merged = (
            pd.concat([st.session_state.index_df, new_idx], ignore_index=True)
              .groupby(["rel_norm", "canonical_file"], as_index=False)
              .agg({
                  "source_file": lambda s: "; ".join(sorted(set([x for x in s if x]))),
                  "raw_name": "first",
                  "base_name": "first",
                  "ext": "first",
                  "rel_after_drive": "first",
              })
        )
        st.session_state.index_df = merged
        st.success(f"Index updated. Total indexed names: {len(merged)}")

    # Load catalog (CSV or JSON)
    if load_catalog_file is not None:
        try:
            if load_catalog_file.name.lower().endswith(".csv"):
                loaded = pd.read_csv(load_catalog_file)
            else:
                loaded = pd.read_json(load_catalog_file)
            needed = {"canonical_file", "source_file", "raw_name", "base_name", "ext", "rel_after_drive", "rel_norm"}
            if not needed.issubset(set(loaded.columns)):
                raise ValueError("Catalog missing required columns.")
            st.session_state.index_df = loaded
            st.success(f"Loaded catalog with {len(loaded)} names.")
        except Exception as e:
            st.error(f"Failed to load catalog: {e}")

    # Index summary + table
    idx = st.session_state.index_df

    met_left, met_mid, met_right = st.columns(3)
    with met_left:
        st.metric("Indexed media names", len(idx))
    with met_mid:
        st.write("")
    with met_right:
        if not idx.empty:
            if save_catalog_as == "CSV":
                csv_bytes = idx.to_csv(index=False).encode("utf-8")
                st.download_button("Download catalog (CSV)", data=csv_bytes, file_name="cvat_catalog.csv", mime="text/csv")
            else:
                json_bytes = idx.to_json(orient="records").encode("utf-8")
                st.download_button("Download catalog (JSON)", data=json_bytes, file_name="cvat_catalog.json", mime="application/json")

    with st.expander("View index (shows relative path after drive when available)", expanded=False):
        st.dataframe(idx[[
            "source_file", "raw_name", "base_name", "ext", "rel_after_drive", "canonical_file", "rel_norm"
        ]], width="stretch", height=320)

    # Prepare candidates
    cand_df_files = candidates_from_uploaded_files(cand_files)

    list_paths: List[str] = []
    if cand_paths_file is not None:
        try:
            if cand_paths_file.name.lower().endswith('.csv'):
                dfp = pd.read_csv(cand_paths_file, header=None)
                list_paths = dfp.iloc[:, 0].astype(str).tolist()
            else:
                list_paths = cand_paths_file.getvalue().decode('utf-8', errors='ignore').splitlines()
        except Exception as e:
            st.error(f"Failed to read path list: {e}")
    list_paths.extend(parse_paths_text(cand_paths_text))

    cand_df_paths = candidates_from_paths(list_paths)

    # Merge both candidate sources (align columns)
    all_cands = pd.concat([cand_df_files, cand_df_paths], ignore_index=True, sort=False)
    if not all_cands.empty:
        for col in ["rel_norm", "candidate_rel", "size_MB", "ext", "canonical_file"]:
            if col not in all_cands.columns:
                all_cands[col] = ""

    # Run duplicate check
    if run_check:
        mode = "relative" if match_mode.startswith("Relative") else "filename"
        results = compare_candidates(all_cands, idx, mode)
        if results.empty:
            st.info("No candidate videos provided.")
        else:
            # Metrics
            dup_count = int(results["in_index"].sum())
            new_count = int((~results["in_index"]).sum())
            m1, m2, m3 = st.columns(3)
            with m1:
                st.metric("Likely duplicates", dup_count)
            with m2:
                st.metric("New (not in index)", new_count)
            with m3:
                st.metric("Match mode", "Relative path" if mode == "relative" else "Filename only")

            st.subheader("Results")
            show_cols = [
                "candidate_name", "candidate_rel", "size_MB", "ext",
                "in_index", "matched_sources", "index_rel_after_drive", "example_index_name", "match_mode"
            ]
            for c in show_cols:
                if c not in results.columns:
                    results[c] = ""
            st.dataframe(results, width="stretch", height=300)

            # Download CSV report
            rep_bytes = results[show_cols].to_csv(index=False).encode("utf-8")
            st.download_button(
                "Download results (CSV)", data=rep_bytes,
                file_name="cvat_duplicate_check_results.csv", mime="text/csv"
            )

st.caption("© 2025 • CVAT Duplicate Upload Checker • Streamlit app (filename + relative-path modes)")
