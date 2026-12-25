<div align="center">

<h1>3D CAD Studio</h1>

<p><strong>A local-first parametric 3D CAD desktop suite pairing exact OpenCASCADE B-Rep modeling with a high-speed NumPy ParaMesh pipeline and hardware-accelerated OpenGL shaders.</strong></p>

<p>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/Platform-Windows%2011%20x64-0078D6?style=flat-square&logo=windows&logoColor=white" alt="Windows 11 x64" />
  <img src="https://img.shields.io/badge/Kernel-OpenCASCADE%20%2B%20ParaMesh-D92B2B?style=flat-square" alt="Dual Kernel" />
  <img src="https://img.shields.io/badge/OpenGL-4.6%20%C2%B7%208%C3%97%20MSAA-5586A4?style=flat-square&logo=opengl&logoColor=white" alt="OpenGL 8x MSAA" />
  <img src="https://img.shields.io/badge/Fusion%20Parity-94.0%25%20Weighted-16A34A?style=flat-square" alt="94.0% Parity" />
  <img src="https://img.shields.io/badge/Tests-20%2F20%20Passing-22C55E?style=flat-square" alt="20 of 20 Tests Passing" />
</p>

<p>
  <a href="https://verajarorag12.github.io/3d-cad-studio/"><strong>Live Website</strong></a> &bull;
  <a href="#download">Download</a> &bull;
  <a href="#installation--setup">Setup</a> &bull;
  <a href="#first-run-guide">First Run</a> &bull;
  <a href="#supported-formats">Formats</a> &bull;
  <a href="#workspaces--capabilities">Workspaces</a> &bull;
  <a href="#viewport--shaders">GPU Shaders</a> &bull;
  <a href="#troubleshooting">Troubleshooting</a>
</p>

<img src="website/assets/v8_dark_hub.png" alt="3D CAD Studio Dark Mode Ribbon and Parametric Hub" width="880" />

</div>

---

## Highlights

* **Dual Geometry Kernel** — Exact **OpenCASCADE (`build123d`)** solids coexist with **ParaMesh**, an indexed NumPy triangle engine for high-density `.stl`, `.obj`, and `.3mf` assets.
* **Drop-In Universal Translators** — Drag and drop `.stl`, `.obj`, `.3mf`, `.step`/`.stp`, `.iges`/`.igs` (automatic surface sewing), `.brep`, `.dxf` (R2010), or `.svg` files straight onto the viewport.
* **GPU-Resident OpenGL Viewport** — Persistent VBO/EBO buffers with **8× MSAA**, metallic Fresnel shading, soft contact shadows, ViewCube camera presets, and live inspection shaders.
* **Live Parametric Cascade (`fx`)** — Edit named parameters or roll back the timeline; dependent sketches, extrusions, holes, fillets, and patterns recompute automatically.
* **Sheet Metal & Plastic Tools** — Compute 90° bend allowance (`π/2 × (R + K × t)`), unfold flat patterns, and author injection-mold ribs, bosses, and snap-fits.
* **Offline & Local-First** — Runs completely on your machine with zero cloud lock-in, **Demo / Demo 2** local accounts, an 8-sector **Right-Click Marking Menu**, and a standalone Windows installer.

---

## System Requirements

| Component | Minimum | Recommended |
| :--- | :--- | :--- |
| **OS** | Windows 10/11 (64-bit) | Windows 11 (64-bit) |
| **GPU** | Integrated graphics (OpenGL 3.3+) | Dedicated GPU recommended for large assemblies & 8× MSAA |
| **RAM** | 8 GB | 16 GB+ for dense STL/STEP assemblies |
| **Disk Space** | ~500 MB (installer / runtime) | 2 GB+ including Python `uv` environment |
| **Source Runtime** *(optional)* | Python `3.12` (`>=3.12,<3.13`) + [`uv`](https://docs.astral.sh/uv/) | Latest `uv` toolchain |

---

## Download

Download the latest Windows build directly from **[GitHub Releases (`v0.1.0`)](https://github.com/verajarorag12/3d-cad-studio/releases/tag/v0.1.0)** or clone the repository:

| Package | Link / Source | Best For |
| :--- | :--- | :--- |
| **Windows Installer** | [`3D CAD Setup.exe`](https://github.com/verajarorag12/3d-cad-studio/releases/download/v0.1.0/3D.CAD.Setup.exe) | Full install with Start Menu, Desktop shortcut, and Uninstall entry |
| **Direct Launcher** | [`3D CAD.exe`](https://github.com/verajarorag12/3d-cad-studio/releases/download/v0.1.0/3D.CAD.exe) | Launching directly inside a cloned/extracted repo |
| **Batch Launcher** | `Launch 3D CAD.bat` | One-click Windows fallback launcher |
| **Git Clone** | `https://github.com/verajarorag12/3d-cad-studio.git` | Developers running, testing, or rebuilding with `uv` |

> **Note:** If you downloaded the repository as a `.zip` archive from GitHub (**Code &rarr; Download ZIP**), extract it completely before running the installer or launcher.

---

## Installation & Setup

### Option 1 — Install with `3D CAD Setup.exe` (Recommended for Most Users)

1. Download **`3D CAD Setup.exe`** from the **[v0.1.0 Release page](https://github.com/verajarorag12/3d-cad-studio/releases/tag/v0.1.0)**.
2. Double-click **`3D CAD Setup.exe`**.
   * If Windows SmartScreen warns about an unsigned local executable, select **More info &rarr; Run anyway**.
3. Follow the installer prompts to create Start Menu and Desktop shortcuts.
4. Launch **3D CAD Studio** from the Start Menu or Desktop icon.

### Option 2 — Clone & Run from Source (Python 3.12 + `uv`)

1. **Install `uv`** (skip if already installed):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

2. **Clone this repository, install dependencies & launch the app**:

```powershell
git clone https://github.com/verajarorag12/3d-cad-studio.git
cd 3d-cad-studio
uv sync
uv run cad-studio
```

3. **Run the automated kernel + GUI test suite** to confirm your setup works:

```powershell
uv run pytest
```

### Option 3 — Live Showcase Website (GitHub Pages)

Visit the live scrolling showcase directly at **[https://verajarorag12.github.io/3d-cad-studio/](https://verajarorag12.github.io/3d-cad-studio/)** — or open it locally:

```powershell
start website\index.html
```

<details>
<summary><strong>Rebuild EXEs & Run Parity Audit</strong> (Developer Commands)</summary>

```powershell
# Rebuild 3D CAD.exe and 3D CAD Setup.exe
uv run python tools/build_exe.py

# Print the weighted Fusion parity scorecard
uv run python -c "from cad_app.accuracy import compute_parity_report; print(compute_parity_report())"
```

</details>

---

## First-Run Guide

1. **Splash Screen & Profile Selection:** On launch, a compact 3D splash screen transitions into the workspace. Switch between the built-in local profiles (**Demo** and **Demo 2**) from the top-right account menu.
2. **Home Hub vs. Design Workspace:**
   * Start on the **Home Hub** to see recent files and quick-start buttons (`+ New`, `New Part Design`, `Open`, `Import STL/CAD`).
   * Click **New Part Design** (or choose a workspace type inside **+ New**) to enter the 9-tab parametric viewport.
3. **Theme Toggle:** Use the top-right **Light / Dark** toggle button to switch between Precision Light and Dark Studio modes immediately.
4. **Importing Your First Part:** Drag any `.stl`, `.obj`, `.3mf`, `.step`, `.iges`, `.brep`, `.dxf`, or `.svg` file directly onto the 3D canvas — or use **File &rarr; Import**.
5. **Fast Commands:** Press **`S`** anywhere in the viewport to open fuzzy **Command Search**, or **Right-Click** on the canvas for the 8-sector **Radial Marking Menu**.

---

## Supported Formats

| Extension | Direction | Backing Engine | Key Behavior |
| :--- | :--- | :--- | :--- |
| **`.stl`** (Binary & ASCII) | Import & Export | ParaMesh / NumPy | Sub-80 ms load with persistent GPU VBO/EBO buffers (`3,796` tris in `74 ms`) |
| **`.obj`** | Import & Export | ParaMesh Mesh | Triangle mesh ingestion with vertex welding & crease normals |
| **`.3mf`** | Import & Export | `lib3mf` | Multi-mesh manufacturing container import/export |
| **`.step` / `.stp`** | Import & Export | OpenCASCADE B-Rep | Lossless AP214/AP203 solid & assembly interchange |
| **`.iges` / `.igs`** | Import & Export | OpenCASCADE + Sewing | Automatic `BRepBuilderAPI_Sewing` shell closure to manifold solid |
| **`.brep`** | Import & Export | OpenCASCADE Native | Direct exact topological serialization |
| **`.dxf`** (R2010) | Import & Export | `ezdxf` | 2D sketch profile interchange for laser & waterjet routing |
| **`.svg`** | Import | `svgelements` | Path extraction with Shoelace filter stripping degenerate hairline slits |

---

## Workspaces & Capabilities

3D CAD Studio organizes modeling operations across **9 Ribbon Tabs**:

<details>
<summary><strong>Expand Full Feature & Workspace Reference</strong> (Solid, Surface, Mesh, Sheet Metal, Plastic, Inspect)</summary>

| Workspace Tab | Core Commands & Operators |
| :--- | :--- |
| **Solid** | Sketch (`Line`, `Rectangle`, `Circle`, `2-Point Arc`), `Extrude`, `Revolve`, `Hole` (`Simple`, `Countersink`, `Counterbore`), `Shell`, `Sweep`, `Loft`, `Pattern`, `Mirror`, `Fillet`, `Chamfer`, `Combine` (`Join`/`Cut`/`Intersect`), `Split Body`, `Move/Copy`, `Primitives` |
| **Surface** | `Patch`, `Thicken`, `Stitch`, `Trim`, `Extend` |
| **Mesh** | `Tessellate`, `Repair` (non-manifold & hole healing), `Reduce` (quadric decimation), `Smooth` (Laplacian), `Plane Cut`, `Convert Mesh to B-Rep Solid` |
| **Sheet Metal** | `Flange`, `Hem`, `Sheet Rules`, `Unfold Flat Pattern` (configurable `K-Factor`, thickness, bend radius) |
| **Plastic** | `Mounting Boss`, `Structural Rib`, `Snap-Fit` |
| **Inspect & Utilities** | `Section Analysis` (`GL_CLIP_PLANE0`), `Zebra Stripes`, `Draft Angle`, `Curvature Map`, `Measure Geometry`, `Parameters (fx)`, `Fusion Parity Audit` |
| **Light / Dark Shell** | Instant theme switcher, `ViewCube` (`Top`, `Front`, `Right`, `Iso`, `Fit`), Material finishes (`Aluminum`, `Steel`, `Brass`, `Anodized Blue`, `ABS White`, `Graphite`) |

</details>

---

## Viewport & Shaders

| Control / Shader | Input / Toggle | What It Does |
| :--- | :--- | :--- |
| **Orbit / Pan / Zoom** | `Right` or `Middle` Drag / `+Shift` / `Scroll` | Smooth quaternion camera control anchored around the model |
| **Radial Marking Menu** | `Right-Click` on canvas | 8-sector wheel (`Extrude`, `Sketch`, `Fillet`, `Combine`, `Section`, `Fit`, `New`, `Repeat`) |
| **Command Search** | Press `S` | Fuzzy command launcher across solid, mesh, surface, and sheet-metal actions |
| **Section Analysis** | Inspect &rarr; Section | Real-time `GL_CLIP_PLANE0` slice across `X`, `Y`, or `Z` planes |
| **Zebra / Draft / Curvature** | Inspect &rarr; Display | Fragment shaders evaluating G1/G2 continuity, `±3°` draft undercuts, and surface radius |

---

## Troubleshooting

* **App doesn't open from `3D CAD.exe`:** Make sure the full repository folder is intact and run `uv run cad-studio` from PowerShell inside `3d-cad-studio` to inspect any console error.
* **Wrong Python version selected:** `pyproject.toml` requires Python `>=3.12,<3.13`. Run `uv python install 3.12` and then `uv sync`.
* **Integrated vs. dedicated GPU:** 3D CAD Studio works on modern integrated graphics with OpenGL 3.3+. For smoother frame rates on heavy STL/STEP assemblies, a dedicated GPU is recommended — on dual-GPU laptops, set `3D CAD.exe` (or Python) to **High performance** in **Windows Settings &rarr; System &rarr; Display &rarr; Graphics**.
* **Black or blank viewport over Remote Desktop / headless session:** Update your graphics driver or test locally on the physical display; headless software OpenGL runs at `0× MSAA` fallback.

---

## Benchmarks & Verification

Verified after migrating to persistent GPU VBO/EBO buffers on Windows 11 with Desktop OpenGL (`8× MSAA`, dedicated GPU recommended for peak performance):

| Benchmark / Suite | Before Optimization | Verified Result | Notes |
| :--- | :--- | :--- | :--- |
| **Flanged Hub `.stl` (`3,796` tris)** | `104 ms` | **`74 ms`** (`-29%`) | ParaMesh upload + persistent EBO |
| **L-Bracket + Zebra Shader** | `241 ms` | **`172 ms`** (`-29%`) | Live cosine reflection pass |
| **Full `pytest` Suite (`20` tests)** | `80.3 s` | **`60.7 s`** (`-24%`) | `15` kernel + `5` PySide6 GUI smoke tests |
| **Fusion Feature Parity Audit** | `82.6%` (`33` matched) | **`94.0%`** (`41` matched) | Audited against `29` tabs & `86` panels |

<div align="center">

<sub>Built in <code>cad-app</code> with PySide6, PyOpenGL, NumPy, build123d (OpenCASCADE), lib3mf, ezdxf, and svgelements.</sub>

</div>
