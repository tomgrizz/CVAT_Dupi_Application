# CVAT Duplicate Upload Checker (Streamlit)

Prevent uploading duplicate **videos** to [CVAT](https://cvat.ai/) by checking your next batch against what’s **already in CVAT**. The app builds an index from your CVAT **annotation exports** and compares new candidates using either:

- **Filename-only** matching (robust normalization)
- **Relative path after drive** (Windows/UNC paths like `D:\Credit\2023\...\1.mp4 → Credit\2023\...\1.mp4`)

> Runs locally in your browser (Streamlit on `http://127.0.0.1:<port>`). No data leaves your machine.

---

## ✨ Features

- **Build an index** from one or more CVAT exports:
  - XML **CVAT for video 1.x** (recommended for video tasks)
  - JSON exports that contain `file_name` (e.g., COCO-style)
  - ZIP archives containing XML/JSON
- **Extracts full Windows paths** found in `<meta><project><tasks><task><name>` and keeps only the **portion after the drive** (or after the UNC share)
  - Example: `"D:\\Credit\\2023\\08082023-08112023\\23  08  08  13  00\\1.mp4"` → `Credit\\2023\\08082023-08112023\\23  08  08  13  00\\1.mp4`
  - Handles quotes and backslash variations
- **Two matching modes**
  1. **Filename-only** (case-insensitive; removes spaces/underscores/dashes/parentheses; drops extension)
  2. **Relative path after drive** for precise matching across folders
- **Flexible candidate inputs**
  - Upload candidate **video files** (`.mp4, .mov, .avi, .mkv, .m4v, .wmv`) for filename-only matching
  - Paste or upload a **TXT/CSV list of full paths** to enable relative-path matching
- **Results & exports**
  - Flags likely duplicates with where they were found
  - Download **CSV report**
  - Save/load the **catalog** (index) as CSV/JSON for reuse

---

## 🧠 How it works

- **Relative path after drive** extraction:
  - Accepts drive-letter paths (`C:\…`, `D:\…`) and UNC paths (`\\server\share\…`)
  - Stores only the portion **after** `C:\` (or after the UNC `\\server\share\`)
  - Normalizes separators and case for stable comparisons
- **Filename-only canonicalization**:
  - Lowercase, **drop extension**, strip spaces/underscores/dashes/parentheses
  - Useful when you can’t provide local paths (browsers don’t expose them)

Example (from CVAT XML export):

```xml
<meta>
  <project>
    <tasks>
      <task>
        <name>"D:\Credit\2023\08082023-08112023\23  08  08  13  00\1.mp4"</name>
        <source>1.mp4</source>
      </task>
    </tasks>
  </project>
</meta>
```

---

## 📦 Requirements

- **Python**: 3.12 recommended (works with 3.10+)
- **OS**: Windows (relative-path extraction is Windows/UNC–aware). macOS/Linux can still use filename-only mode.
- **Packages**: `streamlit`, `pandas`

---

## 🚀 Quickstart

Clone or copy this repo/folder, then in a terminal from the project root:

```powershell
python -m pip install -U pip
python -m pip install streamlit pandas
python -m streamlit run app.py
```

If you’re using a **virtual environment** but PowerShell script execution is blocked on a gov PC, skip activation and call Python directly:

```powershell
# Create venv (one-time)
py -3.12 -m venv .venv

# Install into the venv without activating
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install streamlit pandas

# Run Streamlit via module
.\.venv\Scripts\python.exe -m streamlit run app.py
```

> **Do not** run `python app.py` directly; Streamlit apps must be launched as a module (or via `streamlit run`).

---

## 🖥️ VS Code tips

- **Interpreter**: `Ctrl+Shift+P` → *Python: Select Interpreter* → choose `.venv\Scripts\python.exe`
- **Debug/Run with ▶**: add **.vscode/launch.json**:

```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "Streamlit: run app.py",
      "type": "python",
      "request": "launch",
      "module": "streamlit",
      "args": ["run", "app.py", "--server.headless=true"],
      "console": "integratedTerminal",
      "justMyCode": true
    }
  ]
}
```

---

## 📤 Export from CVAT

In CVAT (for **video tasks**):

1. Open the task/project
2. **Export → Annotations → CVAT for video 1.x (XML)**
3. Optionally download as ZIP (you can upload the ZIP directly to this app)

---

## 🧪 Using the app

1. **Load CVAT exports**
   - Upload one or more XML/JSON/ZIP files
   - Click **Build / Extend Index**
2. **Choose match mode**
   - *Filename only* (simple; uses uploaded candidate filenames)
   - *Relative path after drive* (more precise; needs a list of full Windows paths)
3. **Add candidate videos**
   - Upload files (for filename-only), and/or
   - Paste or upload a TXT/CSV of **full paths** for relative-path matching
4. **Check for duplicates**
   - Review results table; download CSV if needed
5. **(Optional) Save/Load catalog**
   - Reuse the index without re-uploading exports

**Result columns** (selected):

- `in_index` — Duplicate flag
- `matched_sources` — Which export(s) contained the match
- `index_rel_after_drive` — Stored relative path from the index
- `example_index_name` — One example raw entry from the index

---

## 🔒 Security & privacy

- The app runs locally and serves a page on `127.0.0.1`.
- Files are processed in-memory by Streamlit/Python and are not uploaded to any external service.

---

## 🛠️ Troubleshooting

- **“missing ScriptRunContext / bare mode”**: You ran the file directly. Use `python -m streamlit run app.py`.
- \`\`\*\* not recognized\*\*: Use `python -m streamlit run app.py` or add your Python *Scripts* folder to `PATH`.
- \`\`: Your VS Code is using a different interpreter (e.g., Python 3.13). Select the project venv or install packages into the interpreter you’re running.
- **PowerShell blocks venv activation**: Use the venv’s `python.exe` directly (see Quickstart). Alternatively, `cmd /k ".\.venv\Scripts\activate.bat"`.
- \*\*Streamlit deprecation: \*\*\`\`: This app uses `width="stretch"` for `st.dataframe` (Streamlit ≥ 1.49). If warnings appear, ensure you’re running the latest code.

---

## 📄 License

Choose a license and add it as `LICENSE` (e.g., MIT/Apache-2.0). If unspecified, the default is “all rights reserved.”

---

## 🙏 Acknowledgements

- [CVAT](https://cvat.ai/) for the annotation tooling used to build the index.
