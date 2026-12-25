"""Read-only Autodesk Fusion Add-In to snapshot live workspaces, panels & command definitions."""

from __future__ import annotations

import json
from pathlib import Path
import adsk.core
import adsk.fusion


def run(_context) -> None:
    app = adsk.core.Application.get()
    ui = app.userInterface
    try:
        workspaces = []
        for i in range(ui.workspaces.count):
            ws = ui.workspaces.item(i)
            tabs_out = []
            for t in range(ws.toolbarTabs.count):
                tab = ws.toolbarTabs.item(t)
                panels_out = []
                for p in range(tab.toolbarPanels.count):
                    panel = tab.toolbarPanels.item(p)
                    ctrls = []
                    for c in range(panel.controls.count):
                        ctrl = panel.controls.item(c)
                        cmd_def = getattr(ctrl, "commandDefinition", None)
                        ctrls.append({
                            "id": ctrl.id,
                            "name": cmd_def.name if cmd_def else ctrl.id,
                        })
                    panels_out.append({"id": panel.id, "name": panel.name, "controls": ctrls})
                tabs_out.append({"id": tab.id, "name": tab.name, "panels": panels_out})
            workspaces.append({"id": ws.id, "name": ws.name, "tabs": tabs_out})

        payload = json.dumps({"source": "live_fusion_addin", "workspaces": workspaces}, indent=2)
        targets = [
            Path(__file__).resolve().parents[2] / "build" / "fusion_live_snapshot.json",
            Path.home() / "AppData" / "Local" / "Programs" / "3D CAD" / "build" / "fusion_live_snapshot.json",
            Path(r"C:\Users\Veraj\OneDrive\Desktop\rea\cad-app\build\fusion_live_snapshot.json"),
        ]
        written_path = targets[0]
        for out_path in targets:
            try:
                if out_path == targets[2] and not out_path.parents[1].exists():
                    continue
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(payload, encoding="utf-8")
                written_path = out_path
            except Exception:
                pass
        ui.messageBox(f"Exported {len(workspaces)} workspaces cleanly to:\n{written_path}")
    except Exception as exc:
        if ui:
            ui.messageBox(f"FusionParityInspector error:\n{exc}")


def stop(_context) -> None:
    pass
