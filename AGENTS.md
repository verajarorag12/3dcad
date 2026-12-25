# AGENTS.md — Engineering Rules & Operating Standards for **3D CAD** (`cad-app/`)

> Applies strictly to work inside `c:\Users\Veraj\OneDrive\Desktop\rea\cad-app\`. Never modify tracked files belonging to the parent `morluto/rea` repository.

---

## 1. Planning vs. Implementation Guardrails
- **Respect Plan-Only Requests:** When the user asks to write research or a plan without editing application code (`"just write it dont implement"`), **only edit documentation (`Start.md`, `start_1.md`, `AGENTS.md`)** and perform read-only verification. Never touch `.py`, `.exe`, `.bat`, or config files until explicitly told to implement.
- **Keep Plans & Research Grounded in Reality:** Every claim in `start_1.md` and `Start.md` about Autodesk Fusion, laptop GPUs, or `cad-app` must be backed by direct read-only inspection or command output—never assume or invent file formats, DLLs, driver metrics, or test outcomes.

## 2. Permission, Elevation & Clean-Room Boundaries
- **Explicit Permission Required Before Elevation or Registry Writes:**
  - Never run `Autodesk Fusion` or any process with `RunAs` / Administrator privileges without asking the user first and stating the exact command/purpose.
  - Never modify Windows registry keys (such as `HKCU\Software\Microsoft\DirectX\UserGpuPreferences` for NVIDIA RTX 5050 binding) without explicit user approval.
  - Never modify, patch, crack, or inject into Autodesk Fusion binaries. Only read static files or, with user permission, use Fusion's documented Python Add-In API (`adsk.core`, `adsk.fusion`) for read-only UI/feature enumeration.
- **100% Clean-Room Implementation:**
  - Use Fusion's observed behavior (`start_1.md`) purely as a functional/structural specification. All Python code, QPainter icons, GLSL shaders, C# `.exe` wrappers, and installer logic inside `cad-app/` must remain original clean-room implementations.

## 3. Architectural & Quality Standards
1. **Strict Separation of Layers:**
   - `model.py`: Pure serializable dataclasses (`CadDocument`, `*Feature`, `*Entity`) with version-safe `from_dict`/`to_dict`.
   - `expressions.py`: Safe deterministic formula parser and dependency topological evaluator.
   - `kernel.py`: OpenCASCADE (`build123d` / `OCP`) BRep operations + NumPy/`lib3mf`/`ezdxf` mesh & 2D translators; zero Qt imports.
   - `accuracy.py`: Honest feature-by-feature Fusion parity calculator; never hardcode percentages.
   - `ui/`: PySide6 + Desktop OpenGL VBO/GLSL viewport, ribbon, marking menu, command dialogs, and splash.
2. **Real Commands — Zero Placeholder Aliases:**
   - Never wire distinct ribbon icons (`Stitch`, `Combine`, `Repair`, `Reduce`, `Plane Cut`, `Flange`, `Zebra`, `Draft`) to unrelated placeholder dialogs without either implementing their real feature or explicitly reporting them as `Missing` / `Partial` in `accuracy.py`.
3. **Format-First Usability:**
   - Treat **`.stl` (binary & ASCII)**, **`.obj`**, **`.3mf`**, **`.step`/`.stp`**, **`.iges`/`.igs`**, **`.brep`**, **`.dxf`**, **`.svg`**, and **`.fcad.json`** as first-class citizens across Home, `File ▾`, Ribbon `INSERT ▾`/`CREATE ▾`, and window Drag & Drop.
4. **Hardware GPU First (RTX 5050 Target):**
   - Prefer GPU VBOs/VAOs + GLSL shaders over compatibility `glBegin`/`glEnd` geometry loops.
   - Surface the active OpenGL `GL_RENDERER` and frame telemetry cleanly in the UI so fallback to integrated graphics (`AMD Radeon 780M`) is immediately visible instead of silent.
   - Preserve offscreen/headless compatibility so `pytest` stays deterministic in automated runs.

## 4. Verification Before Claiming Done
Whenever implementing code phases from `Start.md`:
1. Run `uv --directory "c:\Users\Veraj\OneDrive\Desktop\rea\cad-app" run pytest -v` and confirm **all** tests pass with real assertions (no skipped format/GPU tests).
2. Capture and visually inspect rendered screenshots of changed views (`viewport`, shader modes, ribbon tabs, splash).
3. Verify the exact **Fusion Match Accuracy %** computed by `accuracy.py` and the live `GL_RENDERER` reported by the viewport.
4. Rebuild `3D CAD.exe` and `3D CAD Setup.exe` via `uv --directory "c:\Users\Veraj\OneDrive\Desktop\rea\cad-app" run python tools/build_exe.py` and run silent install verification into a temporary directory before finishing.
