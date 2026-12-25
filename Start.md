# Start.md — Master Plan: Taking **3D CAD** From MVP to Finished Product

> **Plan Only — Do Not Implement Until Approved.**
> Technical research and verified Fusion / GPU findings live in [start_1.md](start_1.md). Operating rules live in [AGENTS.md](AGENTS.md). All work remains isolated inside `cad-app/`.

---

## Target Outcome
Transform **3D CAD** (`cad-app`) from an MVP prototype into a heavy-duty, GPU-accelerated, feature-complete clean-room desktop CAD studio with:
1. Universal 3D & 2D CAD/Mesh **Import & Export** led by **`.stl`**, **`.obj`**, **`.3mf`**, **`.step`/`.stp`**, **`.iges`/`.igs`**, **`.brep`**, **`.dxf`**, **`.svg`** + window Drag & Drop.
2. True **NVIDIA GeForce RTX 5050 Laptop GPU** utilization with persistent **VBO/VAO + GLSL shader rendering**, MSAA, soft ground contact shadows, and a heavier tactile CAD studio interface.
3. Bit-by-bit **Autodesk Fusion feature coverage** across all 11 Design tabs + **2D Drawing**, removing placeholder aliases and adding real Solid, Surface, Mesh, Sheet Metal, Plastic, and Inspection tools.
4. A quantitative **Fusion Match Accuracy Rate (`accuracy.py`)** engine + **Autodesk Fusion Inspection Add-In (`tools/fusion_addin_inspector/`)** (run only with explicit user permission) to continuously measure and close parity gaps against live Fusion.

---

## Phase 1 — Universal CAD & Mesh Import / Export (Fixing the `.stp`-Only Bottleneck)

### 1.1 Data Model Extensions (`src/cad_app/model.py`)
- Add `MeshImportFeature` (format `"stl" | "obj" | "3mf"`, source path or embedded compressed mesh payload so `.fcad.json` stays self-contained, source units `"mm" | "cm" | "m" | "in"`, uniform scale, `center_on_origin`, `place_on_ground`, optional `repair_on_load`).
- Extend `StepImportFeature` -> unified BRep import semantics supporting **`.step`**, **`.stp`**, **`.iges`**, **`.igs`**, and **`.brep`** cleanly while preserving backwards compatibility with saved `.fcad.json` files.
- Add `SketchImportFeature` / sketch entity import helper for **`.dxf`** and **`.svg`** curves (`ezdxf`, `svgelements` / `svgpathtools`).

### 1.2 Fast Native + OpenCASCADE Parsers & Writers (`src/cad_app/kernel.py`)
1. **STL Import (Binary & ASCII):**
   - Pure-NumPy vectorized parser auto-detecting 80-byte binary header + uint32 triangle count vs ASCII `solid ... facet normal ...`.
   - Computes vertex/face normals cleanly, applies unit scale (`in -> 25.4 mm`, etc.), optionally welds duplicate vertices and heals inverted winding, and supports optional **Mesh-to-BRep conversion** (`OCP.BRepBuilderAPI_Sewing` for low-poly faceted shapes).
2. **OBJ Import:**
   - Handles `v`, `vt`, `vn`, `f` (positive & negative indices, triangle + quad/n-gon fan triangulation), and multi-group objects cleanly.
3. **3MF Import & Export (`lib3mf`):**
   - Full round-trip support using the already-installed `lib3mf.Wrapper` (preserves units, component transforms, and watertight triangle meshes).
4. **IGES & BREP Import / Export (`OCP.IGESControl`, `OCP.BRepTools`):**
   - Native BRep solid/surface import & export alongside `.step`/`.stp`.
5. **DXF & SVG 2D Sketch Import (`ezdxf`, `svgpathtools`):**
   - Import 2D engineering profiles straight onto any active Sketch plane (`LINES`, `ARCS`, `CIRCLES`, `LWPOLYLINE`, SVG paths -> `PolylineEntity` / `CircleEntity`).

### 1.3 Unified UX & Drag-and-Drop (`main_window.py`, `home_view.py`)
- Upgrade **"Upload / Import STEP"** buttons across **Home**, **`File ▾`**, **`SOLID -> INSERT ▾`**, **`MESH -> CREATE ▾`**, and **`ASSEMBLY -> INSERT ▾`** to **`Import 3D (.stl / .obj / .3mf / .step / .iges)`**.
- Add **Import Dialog Preview** (format detection, triangle/face count, unit selector `mm / cm / m / in`, "Place on XY ground & center" checkbox).
- Enable **window-wide Drag & Drop** for `.stl`, `.obj`, `.3mf`, `.step`, `.stp`, `.iges`, `.igs`, `.brep`, `.dxf`, `.svg`, and `.fcad.json`.

---

## Phase 2 — Laptop RTX 5050 GPU Acceleration & "Heavier" Studio Interface

### 2.1 High-Performance NVIDIA GPU Binding (`main.py`, `tools/build_exe.py`, User-Approved GPU Config)
1. **Desktop OpenGL + Context Setup (`main.py`):**
   - Set `QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseDesktopOpenGL)` and configure `QSurfaceFormat` (`samples=8` with fallback to `4`, 24-bit depth, 8-bit stencil, swap interval synced, core/compatibility shader-capable profile).
2. **Ensuring `NVIDIA GeForce RTX 5050 Laptop GPU` (8,151 MiB VRAM) Instead of `AMD Radeon 780M`:**
   - **Option A (Native Win32 Host Stub):** Compile `3D CAD.exe` as a thin native Win32/C++ (or MSVC/Clang if permitted) loader exporting `DWORD NvOptimusEnablement = 0x00000001;` or embedding Python DLL directly so NVIDIA Optimus switches dynamically.
   - **Option B (User-Approved Windows Graphics Preference):** With explicit user permission, add `GpuPreference=2;` (`High Performance`) in `HKCU\Software\Microsoft\DirectX\UserGpuPreferences` for `3D CAD.exe` and `.venv\Scripts\pythonw.exe` (both dev + installed `%LOCALAPPDATA%\Programs\3D CAD`).
   - Add a clickable **GPU Hardware Telemetry Badge** in the bottom status bar & `UTILITIES` panel displaying active `GL_RENDERER`, VRAM/FPS, triangle count, and a 1-click warning if still running on integrated graphics (`AMD Radeon 780M`).

### 2.2 VBO + GLSL Shader Pipeline (`src/cad_app/ui/viewport.py`)
- Replace per-frame immediate-mode geometry loops with persistent **GPU VBOs & VAOs (`glGenBuffers`, `glBindBuffer`, `glBufferData`, `glDrawElements`)** keyed cleanly to scene revision hashes (zero CPU re-upload while orbiting 250k+ triangle `.stl` meshes!).
- Implement custom **GLSL Vertex + Fragment Shaders**:
  - **Studio PBR-Lite CAD Shader:** Directional key + cool fill + warm rim lighting, metallic/roughness response tuned per `APPEARANCES` preset (`Aluminum`, `Steel`, `Brass`, `Anodized Blue`, `ABS White`, `Graphite`), subtle Fresnel rim edge highlight, and crisp analytical BRep edge overlay.
  - **Soft Ground Contact Shadow & Vignette Stage:** Screen/ground projection shadow beneath active bodies giving real weight and "heavy CAD viewport" presence.
  - **Live GPU Inspection Shaders:**
    - `section_analysis`: Hardware clip plane (`glClipPlane(GL_CLIP_PLANE0, ...)`) + customizable plane offset slider & colored cross-section hatch.
    - `zebra`: Reflective high-frequency monochrome stripes reacting live to surface normals as camera orbits.
    - `draft`: Color ramp (`green -> yellow -> red`) mapping face normal angle against pull vector (`+Z`).
    - `curvature`: Smooth Gaussian / dihedral curvature visualization across faces & mesh vertices.

### 2.3 Heavier, Tactile Fusion-Grade Studio Interface
- **Heavier Anodized Chrome (`theme.py`):** Deeper toolbar elevation borders, subtle metallic gradients on active tabs/panels, sharper 1px hairline dividers, and tactile hover/pressed states (`Ribbon`, `Browser`, `Timeline`, `CommandDialog`).
- **Right-Click Radial Marking Menu (`marking_menu.py`):** Hold/right-click on canvas or selection to trigger Fusion's 8-sector radial pie menu (`Sketch`, `Extrude`, `Fillet`, `Press Pull`, `Hole`, `Move/Copy`, `Measure`, `Delete`).
- **On-Canvas 3D Handle Gizmo:** Interactive directional drag arrows in 3D during `Extrude`, `Offset Plane`, `Press Pull`, `Move`, and `Section Cut`.
- **`S` Key Toolbox & Global Command Search:** Instant floating palette to search & launch any command across all 11 workspaces.

---

## Phase 3 — Complete Autodesk Fusion Command & Feature Parity (Bit-by-Bit)

Eliminate all command aliasing so every ribbon icon performs its distinct real operation backed by `model.py` + `kernel.py`:

| Workspace Tab | Target Real Commands & Kernel Features |
| :--- | :--- |
| **SOLID** | `Create Sketch`, `Extrude`, `Revolve`, `Sweep`, `Loft`, `Hole` (simple/CB/CS), `Pattern` (Rect/Circ), `Mirror`, `Primitives` (**`Box`**, **`Cylinder`**, **`Sphere`**, **`Torus`**), **`CombineFeature`** (`Join` / `Cut` / `Intersect` across multi-body results), **`SplitBodyFeature`**, **`PipeFeature`**, `Fillet`, `Chamfer`, `Shell`, `Press Pull` (face offset), `Move / Copy` transform. |
| **SURFACE** | Open/zero-thickness surface shell extrusion/revolve/sweep/loft + **`PatchFeature`** (planar/boundary surface from closed wire), **`ThickenFeature`** (offset surface into solid), **`StitchFeature`** (`OCP.BRepBuilderAPI_Sewing`), **`ExtendFeature`**, **`TrimFeature`**, **`OffsetSurfaceFeature`**. |
| **MESH (`ParaMesh`)** | **`Mesh Import (.stl/.obj/.3mf)`**, **`Tessellate BRep`**, **`Mesh Repair`** (normal consistency, degenerate removal, vertex weld), **`Mesh Reduce / Decimate`** (target triangle %), **`Mesh Smooth`** (Laplacian smoothing preserving boundary), **`Mesh Plane Cut`** (clip/fill planar cut), **`Convert Mesh -> BRep Solid`** (planar sewing for mechanical `.stl` files), **`Export .stl / .obj / .3mf`**. |
| **SHEET METAL** | **`SheetMetalRules`** (`thickness`, `k_factor`, `bend_radius`, `relief_width`), **`FlangeFeature`** (base + edge bend flange with crisp bend radius), **`HemFeature`**, **`CornerRelief`**, **`UnfoldFeature` / `Flat Pattern`** (computed 2D flat layout + `.dxf` export), **`RefoldFeature`**. |
| **PLASTIC** | **`RibFeature`** (extruded stiffening web along sketch lines), **`BossFeature`** (cylindrical standoff + mounting bore + ribs), **`SnapFitFeature`** (cantilever clip geometry), **`ABS / Polymer Material Rules`**. |
| **INSPECT / UTILITIES** | **`Measure`**, **`Section Analysis`** (live GL clip slider), **`Zebra Analysis`**, **`Draft Angle Analysis`**, **`Curvature Comb / Heat Map`**, **`Interference Check`** (multi-body overlap volume), **`Print / 3D Print Export`**, **`Parameters (fx)`**, **`GPU & Parity Diagnostics`**. |
| **ASSEMBLY & DRAWING** | Explicit multi-component instances + `Joint` origin transforms (`Move`/`Align`), full 2D orthographic **Drawing (`Top`/`Front`/`Right`/`Iso` + dimension callouts + Title Block + SVG/PDF/DXF export)**. |

---

## Phase 4 — Fusion Match Accuracy Rate Engine & Live Add-In Inspector

### 4.1 Live Parity Auditor (`src/cad_app/accuracy.py`)
- Define a structured **Fusion Parity Registry** built directly from verified `start_1.md` capabilities (and optional live Add-In dump JSON) grouped across 10 weighted subsystems:
  1. `File Formats & Translators` (15%) — `.stl`, `.obj`, `.3mf`, `.step`, `.iges`, `.brep`, `.dxf`, `.svg`, `.fcad.json`
  2. `GPU Pipeline & Rendering` (15%) — RTX 5050 OpenGL binding, VBO/VAO pipeline, PBR shaders, shadows, MSAA
  3. `Inspection & Visual Analysis` (10%) — Section cut, Zebra, Draft, Curvature, Measure
  4. `2D Sketcher & Constraints` (10%) — Primitives, slots, polygons, projection, grid/snap, dimensions
  5. `Solid Modeling` (15%) — Extrude, Revolve, Sweep, Loft, Combine, Split, Hole, Shell, Pattern, Mirror, Fillet, Chamfer, Primitives
  6. `Surface Modeling` (7.5%) — Surface extrude/revolve/loft/sweep, Patch, Thicken, Stitch, Trim
  7. `Mesh Workspace (ParaMesh)` (10%) — STL/OBJ/3MF import, Repair, Reduce, Smooth, Plane Cut, Convert-to-BRep
  8. `Sheet Metal & Plastic` (7.5%) — Sheet Metal Rules, Flange, Unfold/Flat Pattern, Rib, Boss
  9. `Assemblies, Params & Timeline` (5%) — Multi-component, `fx` expressions, rollback/suppress, Undo/Redo
  10. `Home, Accounts, 2D Drawing & UX Chrome` (5%) — Home, Demo/Demo 2, Splash 3D, Marking Menu, `S` Search, 2D Drawing
- Compute exact **Verification & Accuracy Score**:
  - `Matched` (`1.0`), `Partial` (`0.5`), `Missing` (`0.0`) with zero hardcoded mock numbers—every capability flag is verified by runtime introspection/tests!
- Expose live **Fusion Parity & GPU Report** modal in-app (`Help ? -> Fusion Match Accuracy Report` & status bar badge: e.g. `Fusion Match: XX.X% | RTX 5050`), showing green/amber/red rows and next highest-impact items.

### 4.2 Permission-Gated Autodesk Fusion Live Inspection Add-In (`tools/fusion_addin_inspector/`)
When — and **ONLY when** — the user grants explicit permission:
1. Deploy a minimal read-only Fusion Python Add-In (`FusionParityInspector.manifest` + `FusionParityInspector.py`) to inspect the live `adsk.core.Application.get()` session (running Autodesk Fusion normally or **Run as Administrator** if the user asks/permits):
   - Exports live `Workspaces`, `ToolbarTabs`, `ToolbarPanels`, `CommandDefinitions` (`id`, `name`, `tooltip`, `resourceFolder` presence — no copyrighted binary copying), `GraphicsDriver`, `ImportManager`/`ExportManager` file filters, and active `Feature` catalog to `cad-app/build/fusion_live_snapshot.json`.
2. Diff `fusion_live_snapshot.json` against `accuracy.py` bit by bit so parity % reflects **verified live Fusion**, never guesswork!

---

## Phase 5 — Automated Verification, GPU Benchmarking & Installer Release
1. **Kernel & Format Tests (`tests/test_cad_kernel.py`):**
   - Binary + ASCII `.stl` import, `.obj` import, `.3mf` import/export, `.iges` + `.brep` roundtrips, `.dxf`/`.svg` sketch import, Boolean `Combine`, `MeshRepair`/`MeshReduce`/`MeshPlaneCut`, `SurfaceThicken`/`Stitch`, `SheetMetalUnfold`, `Rib`/`Boss`.
2. **GPU & GUI Tests (`tests/test_gui_smoke.py`):**
   - Verify VBO allocation & non-empty FBO capture across `shaded_edges`, `section_analysis`, `zebra`, and `draft` modes.
   - Verify drag-and-drop import handler, Marking Menu, `S` Command Search, and **Fusion Match Accuracy** computation (`accuracy.py`).
3. **Executable Rebuilds (`tools/build_exe.py`):**
   - Rebuild `3D CAD.exe` and `3D CAD Setup.exe` cleanly after implementation phases finish and test unattended install + launch.

---

## Explicit Permissions Needed Before Phase 2/4 Elevation Steps
I will **ask you explicitly** before performing either of these actions:
1. Running Autodesk Fusion **as Administrator** / installing the read-only `FusionParityInspector` Add-In into live Autodesk Fusion to capture the exact command/workspace snapshot.
2. Updating Windows Registry GPU preferences (`HKCU\Software\Microsoft\DirectX\UserGpuPreferences`) to pin `.venv\Scripts\pythonw.exe` and `3D CAD.exe` to your **NVIDIA GeForce RTX 5050 Laptop GPU**.
