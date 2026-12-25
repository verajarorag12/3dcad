# start_1.md — Verified Deep Research: Autodesk Fusion Internals, Laptop GPU Pipeline & `cad-app` MVP Audit

> **Status:** Clean-room technical research verified directly from read-only inspection of this laptop's hardware, the installed Autodesk Fusion production build, and `cad-app`'s current source code (`c:\Users\Veraj\OneDrive\Desktop\rea\cad-app`). No proprietary Autodesk binaries, assets, or DLLs were copied, executed with elevation, or modified.

---

## 1. Laptop GPU Hardware & Live OpenGL Probe (Verified on This Machine)

### A. Hardware Adapter Inventory
Queried directly via `nvidia-smi` and `Win32_VideoController`:
- **Discrete High-Performance GPU:** `NVIDIA GeForce RTX 5050 Laptop GPU`
  - **VRAM:** `8,151 MiB` (~8 GB dedicated memory reported by `nvidia-smi`; note that legacy 32-bit WMI `Win32_VideoController.AdapterRAM` overflows at `4,293,918,720` bytes)
  - **Driver:** `621.01` (`32.0.16.2101`, P-State `P8` when idle)
- **Integrated GPU:** `AMD Radeon 780M Graphics`
  - **Driver:** `32.0.22042.8003` (`536,870,912` bytes WMI reported)

### B. Live OpenGL Probe Result in `cad-app`
Running `PySide6.QtOpenGLWidgets.QOpenGLWidget` inside `cad-app\.venv` currently binds to:
- **`GL_VENDOR`:** `ATI Technologies Inc.`
- **`GL_RENDERER`:** `AMD Radeon 780M Graphics`
- **`GL_VERSION`:** `4.6.0 Compatibility Profile Context 25.20.42.08.260121`

**Root Causes Why `cad-app` Feels Light & Does Not Engage the RTX 5050 Properly:**
1. **Windows Hybrid-GPU Routing:** Because `.venv\Scripts\pythonw.exe` and the C#-compiled `3D CAD.exe` shell launcher do not export native `NvOptimusEnablement = 1` inside the OpenGL-owning process (and Windows `UserGpuPreferences` has not been set), Windows Optimus routes `cad-app` to the integrated **AMD Radeon 780M Graphics** instead of the **RTX 5050 Laptop GPU**.
2. **Legacy Immediate-Mode OpenGL Calls (`src/cad_app/ui/viewport.py`):** While face meshes and edge loops have partial array draws, `viewport.py` still executes per-frame compatibility immediate-mode calls (`GL.glBegin(GL.GL_QUADS)`, `GL.glBegin(GL.GL_LINES)`, `GL.glBegin(GL.GL_LINE_LOOP)`, `GL.glBegin(GL.GL_LINE_STRIP)`) instead of persistent GPU **Vertex Buffer Objects (`GL_ARRAY_BUFFER`, `GL_ELEMENT_ARRAY_BUFFER`)**, Core Profile GLSL PBR/silhouette shaders, and hardware 8× MSAA.
3. **No Visual Analysis Shaders:** `viewport.py` lacks GPU GLSL shaders for real-time **Section Clipping + Capped Hatch**, **Zebra Curvature Stripes**, **Draft Angle Heat Map**, **Ground Contact Shadow / Ambient Occlusion**, and **Tactile Gizmo Handles**.

---

## 2. How Autodesk Fusion Works (Verified from Installed Production Build)

Inspected production directory (read-only):
`C:\Users\Veraj\AppData\Local\Autodesk\webdeploy\production\dad436f0fa7ae4c40cb28318de703cf712be1dc7`

### A. Desktop UI Shell & Command Framework
- **Qt 6 Hybrid Architecture:** `Qt6Core.dll`, `Qt6Gui.dll`, `Qt6Widgets.dll`, `Qt6OpenGL.dll`, `Qt6OpenGLWidgets.dll`, `Qt6Quick.dll`, `Qt6QuickControls2.dll`, `Qt6Svg.dll`, `Qt6WebEngineWidgets.dll`.
- **Declarative Ribbon & Command Engine:** `NuBase10.dll`, `NuCommands10.dll`, `NuComponents10.dll`, `NuClientCommands10.dll`.
- **Workspace Sub-Applications (`Applications/`):**
  `Animation`, `CAM360`, `DirectModeling`, `DxfTranslator`, `Electron`, `Fabrication`, `Fusion`, `FusionDoc`, `NTest`, `ParaMesh`, `Simulation`, `VolumetricField`.
- **Observed UI Tabs in `Fusion\UI\FusionUI\Resources\Toolbar\TabToolbars.xml`:**
  - `SolidTab`, `SurfaceTab`, `FormTab`, `SheetMetalTab`, `PlasticTab`, `AssemblyTab`, `ManageTab`, `ToolsTab` (`UTILITIES`), `MbdTab` (`MODEL-BASED DEFINITION`), `AutomationTab`, plus contextual `SketchTab`, `EditSnapshotTab`, `BasefeatureSolidTab`, `BasefeatureSurfaceTab`, `PCBTab`, `PCB3DTab`, `Package3DTab`, `RenderTab`.

### B. One Graphics System (`OGS`) & Driver Selection (`adsk/defs/adsk/core.py`)
- **Verified DLLs:** `OGSDeviceDX11.dll`, `OGSDeviceDX10.dll`, `OGSDeviceOGL4.dll`, `OGSGraphics.dll`, `OGSRapidRT.dll`, `OGSRapidRTShaders.dll`, `OGSProtein.dll`, `OGSArchive.dll`, `OGSFBXAssetTranslator.dll`.
- **Verified `GraphicsPreferences` / `GraphicsDrivers` enum (`adsk.core`):**
  `DirectX11GraphicsDriver`, `AutoSelectGraphicsDriver`, `OpenGLCoreProfileGraphicsDriver`, `OpenGLGraphicsDriver`, `DesktopGLGraphicsDriver`, `VulkanGraphicsDriver`, `WarpGraphicsDriver`, `DirectX9GraphicsDriver`, `OpenGLESGraphicsDriver`.
- **Verified Inspection Analyses (`adsk/defs/adsk/fusion.py`):**
  `AccessibilityAnalysis`, `CurvatureCombAnalysis`, `CurvatureMapAnalysis`, `DraftAnalysis`, `EnvironmentMapAnalysis`, `IsoCurveAnalysis`, `MinimumRadiusAnalysis`, `SectionAnalysis`, `ZebraAnalysis`.

### C. Geometry, Mesh & Sheet Metal Kernels
- **BRep Modeling (`ASM 232`):** `ASMKERN232.dll`, `ASMBOOL232.dll` (Join/Cut/Intersect), `ASMBLND232.dll` (Fillet/Chamfer), `ASMSHL232.dll` (Shell), `ASMSWP232.dll` (Sweep), `ASMSKIN232.dll` (Loft), `ASMUFLD232.dll` (Sheet Metal Unfold/Refold), `ASMHEAL232.dll` (Healing/Stitch), `ASMOFST232.dll`, `ASMLOP232.dll`.
- **Mesh & Facet Engine (`ParaMesh`):** `KryptonSTLGeoutils.dll`, `KryptonVoxelizer.dll`, `tritonmesh.dll`, `mfmesher.exe` / `mfmesher.dll`, `lib3mf.2.dll` / `lib3mf.dll`.

### D. File Translators (`ImportManager`, `ExportManager`, `MeshBodies`)
Verified DLLs: `NaSTLTranslator10.dll`, `NaOBJTranslator10.dll`, `Na3MFTranslator10.dll`, `NaSTEPTranslator10.dll`, `NaIGESTranslator10.dll`, `NaSATTranslator10.dll`, `NaFBXTranslator10.dll`, `NaUSDTranslator10.dll`, `NaPROETranslator10.dll`, `NaSWTranslator10.dll`, `NaEagleTranslator10.dll`, `NaEcadTranslator10.dll`, `SimTranslator10.dll`.

Verified `adsk.core` Import & Export Options:
- **Imports (`ImportOptions` + `MeshBodies.add`):** `.stl` (via `MeshBodies`, unit-aware mm/cm/m/in/ft), `.obj`, `.3mf`, `.step`/`.stp` (`STEPImportOptions`), `.iges`/`.igs` (`IGESImportOptions`), `.sat` (`SATImportOptions`), `.smt` (`SMTImportOptions`), `.f3d`/`.f3z` (`FusionArchiveImportOptions`), `.dxf` (`DXF2DImportOptions`), `.svg` (`SVGImportOptions`), `.brd`/`.sch` (`ElectronicsImportOptions`).
- **Exports (`ExportOptions`):** `STLExportOptions`, `OBJExportOptions`, `C3MFExportOptions`, `STEPExportOptions`, `STEPFlatPatternExportOptions`, `IGESExportOptions`, `DXFSketchExportOptions`, `DXFFlatPatternExportOptions`, `DWGFlatPatternExportOptions`, `SATExportOptions`, `SMTExportOptions`, `USDExportOptions`, `FusionArchiveExportOptions`.

### E. Live Fusion Inspection via Official Add-In API (`adsk.core`, `adsk.fusion`)
Fusion exposes `API\Python\packages\adsk\defs\adsk\{core,fusion,cam,drawing,electron,sim,volume}.py` and runs bundled extensions under `API\InternalAddins` (`SystemModeler`, `ManufacturingSustainabilityInsights`, `ElectronicsPackageGenerator`, `parts4cad`, etc.).
- With explicit user permission, a lightweight clean-room **Fusion Inspection Add-In** (`adsk.core.Application.get().userInterface`) can run inside live Autodesk Fusion (normal or elevated if required by the user's installation) to enumerate `workspaces -> toolbarTabs -> toolbarPanels -> controls -> commandDefinitions` bit by bit into a JSON audit schema—without guessing menu hierarchies or scraping binaries.

---

## 3. Verified `cad-app` Capabilities vs. Missing Finished-Product Gaps

### A. Verified Dependencies Already Available in `cad-app\.venv`
Checked directly in Python (`cad-app\.venv`):
- **`OCP.StlAPI.StlAPI_Reader`** = `True` (`.stl` OpenCASCADE reader available)
- **`OCP.IGESControl.IGESControl_Reader`** = `True` (`.iges`/`.igs` reader/writer available)
- **`OCP.BRepTools.BRepTools`** = `True` (native `.brep` reader/writer available)
- **`lib3mf.Wrapper`** = `True` (`.3mf` library ALREADY installed in `.venv`!)
- **`ezdxf`** (`1.4.5`), **`svgelements`** (`1.9.6`), **`svgpathtools`** (`1.8.0`) = ALREADY installed in `.venv` for `.dxf` & `.svg` 2D sketch import/export!
- **`OpenGL.GL.glGenBuffers`** = `True` (VBO/VAO GPU functions available)

### B. Honest Current State of `cad-app` (MVP Audit)
| Domain | What `cad-app` Currently Does | Verified Gaps Blocking Finished-Product Status |
| :--- | :--- | :--- |
| **3D / 2D File Import** | Imports **`.step` / `.stp`** (`StepImportFeature`) and opens `.fcad.json` only. | **No `.stl` import (binary/ASCII)**, no `.obj` import, no `.3mf` import, no `.iges`/`.igs` import, no `.brep` import, no `.dxf`/`.svg` sketch import, no Drag & Drop. |
| **3D / 2D File Export** | Exports `.step`, `.stl`, `.obj`. | Missing **`.3mf`**, **`.iges`/`.igs`**, **`.brep`**, and **`.dxf` flat pattern / sketch** exports; no mesh unit/refinement selector on import/export. |
| **Laptop GPU Usage** | Compatibility OpenGL (`GL.glBegin`/`GL.glEnd` loops) running on **`AMD Radeon 780M Graphics`**. | Not using **`NVIDIA GeForce RTX 5050 Laptop GPU`**, no persistent GPU VBOs/VAOs, no Core Profile GLSL PBR/Fresnel shaders, no ambient shadow / hardware 8× MSAA pipeline, no live GPU telemetry HUD. |
| **Interface "Heaviness" & UX** | Clean Fusion-inspired light/dark ribbon, browser, timeline, ViewCube, Home, 2-stage 3D splash, `.exe` launcher & installer. | Feels lightweight rather than precision-machined: lacks GPU shading depth, **Marking Menu (radial right-click gesture)**, **Command Search (`S` key)**, **on-canvas 3D move/extrude arrow gizmos**, **live ViewCube home/axis HUD polish**, and dedicated tool dialogs for aliased commands. |
| **Ribbon Command Realness** | Many `SOLID`, `SURFACE`, `MESH`, `SHEET METAL`, `PLASTIC`, `UTILITIES` icons reuse `Extrude`/`Fillet`/`Shell`/`VisualStyle`. | Need distinct first-class features for **Combine (`join`/`cut`/`intersect`)**, **Primitives (`Box`/`Cylinder`/`Sphere`/`Torus`)**, **Split Body**, **Rib/Boss/Snap**, **Surface Thicken/Stitch/Trim/Extend**, **Mesh Repair/Reduce/Smooth/Plane Cut/Convert to BRep**, **Sheet Metal Rules/Unfold/Flat Pattern**, **Pipe/Thread**. |
| **Analysis Modes** | `Measure` dialog + 4 basic display styles (`shaded_edges`, `shaded`, `wireframe`, `hidden_edges`). | Missing real **Section Cut Plane (`GL_CLIP_PLANE0` + cap)**, **Zebra Stripes**, **Draft Angle Heat Map**, and **Curvature / Interference** visual modes. |
| **Fusion Accuracy Rate** | Not implemented (`src/cad_app/accuracy.py` does not exist yet). | Need an automated, honest **Fusion Match Accuracy Engine (`accuracy.py`)** scoring every observed Fusion module (`Matched` / `Partial` / `Missing`) + optional live Add-In JSON verifier. |

---

## 4. Safety, Clean-Room & Permission Findings
1. **Read-Only Static Inspection:** All Fusion DLL/XML/API findings above were gathered read-only without Administrator privileges.
2. **When Explicit Permission Is Required:**
   - Launching Autodesk Fusion as **Administrator** (`Run as Administrator`) or installing/running a live inspection **Add-In** inside Autodesk Fusion.
   - Writing Windows `HKCU\Software\Microsoft\DirectX\UserGpuPreferences` (`GpuPreference=2;`) to force `NVIDIA GeForce RTX 5050 Laptop GPU` selection for `pythonw.exe` and `3D CAD.exe`.
   - Never copy proprietary Autodesk binaries, `.dll`s, icons, or shaders into `cad-app`; every feature must be a clean-room implementation using OpenCASCADE (`OCP`/`build123d`), PySide6, NumPy, `lib3mf`, `ezdxf`, and custom GLSL/OpenGL code.
