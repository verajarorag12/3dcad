"""Build multi-resolution Windows icon, `3D CAD.exe`, and `3D CAD Setup.exe` installer."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from PIL import Image
from PySide6.QtWidgets import QApplication


ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "assets"
BUILD_DIR = ROOT / "build" / "exe"
ICO_PATH = ASSETS_DIR / "3d_cad.ico"
LAUNCHER_EXE = ROOT / "3D CAD.exe"
INSTALLER_EXE = ROOT / "3D CAD Setup.exe"
PAYLOAD_ZIP = BUILD_DIR / "payload.zip"


def _find_csc() -> Path:
    candidates = [
        Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
        Path(r"C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"),
    ]
    for path in candidates:
        if path.exists():
            return path
    found = shutil.which("csc.exe")
    if found:
        return Path(found)
    raise FileNotFoundError("Could not locate .NET csc.exe compiler on Windows.")


def generate_icon() -> Path:
    """Render crisp multi-size `3d_cad.ico` from the programmatic vector app logo."""
    sys.path.insert(0, str(ROOT / "src"))
    from cad_app.ui.icons import get_app_logo_pixmap

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    _ = app

    sizes = [16, 24, 32, 48, 64, 128, 256]
    png_frames: list[Image.Image] = []
    for sz in sizes:
        pm = get_app_logo_pixmap(sz)
        tmp_png = BUILD_DIR / f"icon_{sz}.png"
        pm.save(str(tmp_png), "PNG")
        img = Image.open(tmp_png).convert("RGBA")
        if img.size != (sz, sz):
            img = img.resize((sz, sz), Image.Resampling.LANCZOS)
        png_frames.append(img)

    # Save multi-size Windows icon using the largest image as container
    png_frames[-1].save(
        str(ICO_PATH),
        format="ICO",
        sizes=[(s, s) for s in sizes],
        append_images=png_frames[:-1],
    )
    return ICO_PATH


def build_payload_zip() -> Path:
    """Pack source tree, project manifest, README, and icon into `payload.zip`."""
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    if PAYLOAD_ZIP.exists():
        PAYLOAD_ZIP.unlink()

    with zipfile.ZipFile(PAYLOAD_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for base_file in ("pyproject.toml", "README.md"):
            fp = ROOT / base_file
            if fp.exists():
                zf.write(fp, base_file)
        zf.write(ICO_PATH, "assets/3d_cad.ico")

        src_dir = ROOT / "src"
        for p in sorted(src_dir.rglob("*")):
            if p.is_dir():
                continue
            if "__pycache__" in p.parts or p.suffix in (".pyc", ".pyo"):
                continue
            rel = p.relative_to(ROOT).as_posix()
            zf.write(p, rel)

        addin_dir = ROOT / "tools" / "fusion_addin_inspector"
        if addin_dir.exists():
            for p in sorted(addin_dir.rglob("*")):
                if p.is_dir() or "__pycache__" in p.parts:
                    continue
                zf.write(p, p.relative_to(ROOT).as_posix())

        snap_file = ROOT / "build" / "fusion_live_snapshot.json"
        if snap_file.exists():
            zf.write(snap_file, "build/fusion_live_snapshot.json")

    return PAYLOAD_ZIP


_LAUNCHER_CS = r'''
using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Windows.Forms;

namespace CadStudioLauncher
{
    static class Program
    {
        private static string QuoteArg(string arg)
        {
            if (string.IsNullOrEmpty(arg)) return "\"\"";
            if (arg.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return arg;
            var sb = new StringBuilder("\"");
            int bs = 0;
            foreach (char c in arg)
            {
                if (c == '\\') { bs++; }
                else if (c == '"') { sb.Append('\\', bs * 2 + 1); sb.Append('"'); bs = 0; }
                else { sb.Append('\\', bs); sb.Append(c); bs = 0; }
            }
            sb.Append('\\', bs * 2);
            sb.Append('"');
            return sb.ToString();
        }

        private static bool TryResolveRoot(out string rootDir, out string pythonwPath)
        {
            string exeDir = Path.GetDirectoryName(Application.ExecutablePath) ?? AppDomain.CurrentDomain.BaseDirectory;
            string localInstalled = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Programs", "3D CAD");

            string[] roots = new[] {
                exeDir,
                Path.GetFullPath(Path.Combine(exeDir, "..")),
                localInstalled,
            };

            foreach (string r in roots)
            {
                if (string.IsNullOrEmpty(r) || !Directory.Exists(r)) continue;
                string pyw = Path.Combine(r, ".venv", "Scripts", "pythonw.exe");
                string py = Path.Combine(r, ".venv", "Scripts", "python.exe");
                string mainPy = Path.Combine(r, "src", "cad_app", "main.py");
                if (File.Exists(mainPy) && (File.Exists(pyw) || File.Exists(py)))
                {
                    rootDir = r;
                    pythonwPath = File.Exists(pyw) ? pyw : py;
                    return true;
                }
            }
            rootDir = exeDir;
            pythonwPath = string.Empty;
            return false;
        }

        [STAThread]
        static int Main(string[] args)
        {
            string rootDir;
            string pythonw;
            if (!TryResolveRoot(out rootDir, out pythonw))
            {
                string setupNear = Path.Combine(
                    Path.GetDirectoryName(Application.ExecutablePath) ?? "",
                    "3D CAD Setup.exe");
                if (File.Exists(setupNear))
                {
                    var res = MessageBox.Show(
                        "3D CAD runtime environment was not found.\n\nLaunch 3D CAD Setup.exe to install now?",
                        "3D CAD Studio",
                        MessageBoxButtons.YesNo,
                        MessageBoxIcon.Information);
                    if (res == DialogResult.Yes)
                    {
                        Process.Start(new ProcessStartInfo(setupNear) { UseShellExecute = true });
                    }
                }
                else
                {
                    MessageBox.Show(
                        "Could not find 3D CAD runtime (.venv\\Scripts\\pythonw.exe).\nPlease run 3D CAD Setup.exe to install the application.",
                        "3D CAD Studio",
                        MessageBoxButtons.OK,
                        MessageBoxIcon.Error);
                }
                return 1;
            }

            var argSb = new StringBuilder("-m cad_app.main");
            foreach (string a in args)
            {
                argSb.Append(' ').Append(QuoteArg(a));
            }

            var psi = new ProcessStartInfo
            {
                FileName = pythonw,
                Arguments = argSb.ToString(),
                WorkingDirectory = rootDir,
                UseShellExecute = false,
                CreateNoWindow = false,
            };
            string srcPath = Path.Combine(rootDir, "src");
            string existingPyPath = Environment.GetEnvironmentVariable("PYTHONPATH") ?? "";
            psi.EnvironmentVariables["PYTHONPATH"] = string.IsNullOrEmpty(existingPyPath)
                ? srcPath
                : srcPath + ";" + existingPyPath;

            try
            {
                Process.Start(psi);
                return 0;
            }
            catch (Exception ex)
            {
                MessageBox.Show("Failed to launch 3D CAD:\n" + ex.Message, "3D CAD Studio", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 2;
            }
        }
    }
}
'''


_INSTALLER_CS = r'''
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

namespace CadStudioInstaller
{
    static class InstallerCore
    {
        public static readonly string AppName = "3D CAD";
        public static readonly string AppVersion = "0.1.0";
        public static readonly string RegKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\3DCADStudio";

        public static string DefaultInstallDir()
        {
            return Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Programs", "3D CAD");
        }

        private static string FindSourceVenv(string setupDir, string targetDir)
        {
            string[] candidates = new[] {
                Path.Combine(setupDir, ".venv"),
                Path.Combine(Path.GetFullPath(Path.Combine(setupDir, "..")), ".venv"),
                Path.Combine(DefaultInstallDir(), ".venv"),
            };
            string targetFull = Path.GetFullPath(targetDir).TrimEnd('\\').ToLowerInvariant();
            foreach (string cand in candidates)
            {
                if (!Directory.Exists(cand)) continue;
                string pyw = Path.Combine(cand, "Scripts", "pythonw.exe");
                if (!File.Exists(pyw)) continue;
                if (Path.GetFullPath(cand).TrimEnd('\\').ToLowerInvariant().StartsWith(targetFull + "\\"))
                    return cand; // Already inside targetDir
                return cand;
            }
            return string.Empty;
        }

        private static int RunCmd(string exe, string args, string cwd, bool ignoreExit = false)
        {
            var psi = new ProcessStartInfo
            {
                FileName = exe,
                Arguments = args,
                WorkingDirectory = cwd,
                UseShellExecute = false,
                CreateNoWindow = true,
            };
            using (var p = Process.Start(psi))
            {
                p.WaitForExit();
                return p.ExitCode;
            }
        }

        private static void WriteResourceToFile(string resourceName, string outPath)
        {
            var asm = Assembly.GetExecutingAssembly();
            using (var s = asm.GetManifestResourceStream(resourceName))
            {
                if (s == null) throw new FileNotFoundException("Embedded resource missing: " + resourceName);
                using (var fs = new FileStream(outPath, FileMode.Create, FileAccess.Write))
                {
                    s.CopyTo(fs);
                }
            }
        }

        private static string EscPs(string v)
        {
            return (v ?? "").Replace("'", "''");
        }

        private static void CreateShortcut(string shortcutPath, string targetExe, string workDir, string iconFile, string desc)
        {
            string dir = Path.GetDirectoryName(shortcutPath);
            if (!Directory.Exists(dir)) Directory.CreateDirectory(dir);
            string script = "$ws = New-Object -ComObject WScript.Shell; "
                + "$s = $ws.CreateShortcut('" + EscPs(shortcutPath) + "'); "
                + "$s.TargetPath = '" + EscPs(targetExe) + "'; "
                + "$s.WorkingDirectory = '" + EscPs(workDir) + "'; "
                + "$s.IconLocation = '" + EscPs(iconFile) + ",0'; "
                + "$s.Description = '" + EscPs(desc) + "'; "
                + "$s.Save()";
            byte[] bytes = Encoding.Unicode.GetBytes(script);
            string b64 = Convert.ToBase64String(bytes);
            RunCmd("powershell.exe", "-NoProfile -ExecutionPolicy Bypass -EncodedCommand " + b64, workDir);
        }

        public static void PerformInstall(
            string installDir,
            bool desktopShortcut,
            bool startMenuShortcut,
            bool registerUninstall,
            bool skipVenv,
            Action<int, string> report)
        {
            string setupDir = Path.GetDirectoryName(Application.ExecutablePath) ?? AppDomain.CurrentDomain.BaseDirectory;
            installDir = Path.GetFullPath(installDir);
            Directory.CreateDirectory(installDir);

            report(12, "Extracting 3D CAD application files...");
            string tmpZip = Path.Combine(Path.GetTempPath(), "cad_payload_" + Guid.NewGuid().ToString("N") + ".zip");
            try
            {
                WriteResourceToFile("cad_payload.zip", tmpZip);
                using (var archive = ZipFile.OpenRead(tmpZip))
                {
                    foreach (var entry in archive.Entries)
                    {
                        if (string.IsNullOrEmpty(entry.Name)) continue;
                        string dest = Path.GetFullPath(Path.Combine(installDir, entry.FullName));
                        if (!dest.StartsWith(installDir + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase) &&
                            !string.Equals(dest, installDir, StringComparison.OrdinalIgnoreCase))
                        {
                            continue;
                        }
                        Directory.CreateDirectory(Path.GetDirectoryName(dest));
                        entry.ExtractToFile(dest, true);
                    }
                }
            }
            finally
            {
                if (File.Exists(tmpZip)) File.Delete(tmpZip);
            }

            report(32, "Installing native 3D CAD.exe launcher...");
            string exeDest = Path.Combine(installDir, "3D CAD.exe");
            WriteResourceToFile("cad_launcher.exe", exeDest);

            string batPath = Path.Combine(installDir, "Launch 3D CAD.bat");
            File.WriteAllText(batPath, "@echo off\r\ncd /d \"%~dp0\"\r\nstart \"3D CAD\" \"%~dp03D CAD.exe\"\r\n");

            if (!skipVenv)
            {
                report(45, "Provisioning Python & OpenCASCADE CAD runtime...");
                string dstVenv = Path.Combine(installDir, ".venv");
                string srcVenv = FindSourceVenv(setupDir, installDir);
                if (!File.Exists(Path.Combine(dstVenv, "Scripts", "pythonw.exe")))
                {
                    if (!string.IsNullOrEmpty(srcVenv) &&
                        !string.Equals(Path.GetFullPath(srcVenv).TrimEnd('\\'), Path.GetFullPath(dstVenv).TrimEnd('\\'), StringComparison.OrdinalIgnoreCase))
                    {
                        int rc = RunCmd(
                            "robocopy.exe",
                            "\"" + srcVenv + "\" \"" + dstVenv + "\" /E /MT:8 /R:1 /W:1 /NFL /NDL /NJH /NJS /NP",
                            installDir);
                        if (rc >= 8)
                        {
                            throw new InvalidOperationException("Failed copying local .venv runtime (robocopy code " + rc + ").");
                        }
                    }
                    else
                    {
                        int rc = RunCmd("uv.exe", "sync --no-dev", installDir);
                        if (rc != 0)
                        {
                            RunCmd("python.exe", "-m venv \"" + dstVenv + "\"", installDir);
                            string pipExe = Path.Combine(dstVenv, "Scripts", "pip.exe");
                            if (File.Exists(pipExe))
                            {
                                RunCmd(pipExe, "install --no-warn-script-location -e \"" + installDir + "\"", installDir);
                            }
                        }
                    }
                }
            }

            string icoFile = Path.Combine(installDir, "assets", "3d_cad.ico");
            string uninstBat = Path.Combine(installDir, "Uninstall 3D CAD.bat");
            string desktopLnk = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                "3D CAD.lnk");
            string startMenuDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.StartMenu),
                "Programs", "3D CAD");
            string startMenuLnk = Path.Combine(startMenuDir, "3D CAD.lnk");

            var uninst = new StringBuilder();
            uninst.AppendLine("@echo off");
            uninst.AppendLine("echo Uninstalling 3D CAD Studio...");
            uninst.AppendLine("if exist \"" + desktopLnk + "\" del /f /q \"" + desktopLnk + "\"");
            uninst.AppendLine("if exist \"" + startMenuDir + "\" rmdir /s /q \"" + startMenuDir + "\"");
            uninst.AppendLine("reg delete \"HKCU\\" + RegKeyPath + "\" /f >nul 2>&1");
            uninst.AppendLine("cd /d \"%TEMP%\"");
            uninst.AppendLine("start \"\" /b powershell.exe -NoProfile -WindowStyle Hidden -Command \"Start-Sleep 2; Remove-Item -LiteralPath '" + EscPs(installDir) + "' -Recurse -Force -ErrorAction SilentlyContinue\"");
            uninst.AppendLine("echo 3D CAD Studio removed.");
            File.WriteAllText(uninstBat, uninst.ToString());

            if (desktopShortcut)
            {
                report(80, "Creating Desktop shortcut...");
                CreateShortcut(desktopLnk, exeDest, installDir, icoFile, "3D CAD Studio — Parametric 3D CAD");
            }
            if (startMenuShortcut)
            {
                report(88, "Creating Start Menu shortcut...");
                CreateShortcut(startMenuLnk, exeDest, installDir, icoFile, "3D CAD Studio — Parametric 3D CAD");
            }
            if (registerUninstall)
            {
                report(94, "Registering in Windows Installed Apps...");
                using (var key = Registry.CurrentUser.CreateSubKey(RegKeyPath))
                {
                    if (key != null)
                    {
                        key.SetValue("DisplayName", "3D CAD Studio");
                        key.SetValue("DisplayVersion", AppVersion);
                        key.SetValue("Publisher", "3D CAD Studio");
                        key.SetValue("DisplayIcon", exeDest);
                        key.SetValue("InstallLocation", installDir);
                        key.SetValue("UninstallString", "cmd.exe /c \"" + uninstBat + "\"");
                        key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                        key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                    }
                }
                // Bind High-Performance discrete GPU (NVIDIA/AMD dGPU) for hardware OpenGL
                try
                {
                    using (var gpuKey = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\DirectX\UserGpuPreferences"))
                    {
                        if (gpuKey != null)
                        {
                            string pywV = Path.Combine(installDir, ".venv", "Scripts", "pythonw.exe");
                            string pyV = Path.Combine(installDir, ".venv", "Scripts", "python.exe");
                            gpuKey.SetValue(exeDest, "GpuPreference=2;", RegistryValueKind.String);
                            if (File.Exists(pywV)) gpuKey.SetValue(pywV, "GpuPreference=2;", RegistryValueKind.String);
                            if (File.Exists(pyV)) gpuKey.SetValue(pyV, "GpuPreference=2;", RegistryValueKind.String);
                            string cfg = Path.Combine(installDir, ".venv", "pyvenv.cfg");
                            if (File.Exists(cfg))
                            {
                                foreach (string line in File.ReadAllLines(cfg))
                                {
                                    if (line.StartsWith("home", StringComparison.OrdinalIgnoreCase) && line.Contains("="))
                                    {
                                        string homeDir = line.Split(new[] { '=' }, 2)[1].Trim();
                                        string basePyw = Path.Combine(homeDir, "pythonw.exe");
                                        string basePy = Path.Combine(homeDir, "python.exe");
                                        if (File.Exists(basePyw)) gpuKey.SetValue(basePyw, "GpuPreference=2;", RegistryValueKind.String);
                                        if (File.Exists(basePy)) gpuKey.SetValue(basePy, "GpuPreference=2;", RegistryValueKind.String);
                                    }
                                }
                            }
                        }
                    }
                }
                catch { }
            }

            report(100, "3D CAD installed successfully!");
        }
    }

    sealed class SetupForm : Form
    {
        private TextBox _txtDir;
        private CheckBox _chkDesktop;
        private CheckBox _chkStartMenu;
        private CheckBox _chkLaunch;
        private ProgressBar _bar;
        private Label _lblStatus;
        private Button _btnInstall;
        private Button _btnCancel;
        private Button _btnBrowse;
        private bool _finished = false;

        public SetupForm()
        {
            Text = "3D CAD Studio Setup v" + InstallerCore.AppVersion;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(560, 390);
            BackColor = Color.FromArgb(14, 18, 25);
            ForeColor = Color.FromArgb(241, 245, 249);
            Font = new Font("Segoe UI", 9.5f);
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

            var hero = new Panel { Dock = DockStyle.Top, Height = 104, BackColor = Color.FromArgb(8, 10, 15) };
            hero.Paint += (s, e) =>
            {
                var g = e.Graphics;
                g.SmoothingMode = SmoothingMode.AntiAlias;
                using (var br = new LinearGradientBrush(hero.ClientRectangle, Color.FromArgb(7, 9, 14), Color.FromArgb(24, 31, 44), 25f))
                {
                    g.FillRectangle(br, hero.ClientRectangle);
                }
                using (var pen = new Pen(Color.FromArgb(255, 122, 24), 2.5f))
                {
                    g.DrawLine(pen, 0, hero.Height - 2, hero.Width, hero.Height - 2);
                }
                using (var badgeBrush = new LinearGradientBrush(new Rectangle(24, 22, 56, 56), Color.FromArgb(255, 122, 24), Color.FromArgb(234, 88, 12), 45f))
                {
                    g.FillRectangle(badgeBrush, 24, 22, 56, 56);
                }
                using (var f3d = new Font("Segoe UI", 18f, FontStyle.Bold))
                using (var sf = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center })
                {
                    g.DrawString("3D", f3d, Brushes.White, new RectangleF(24, 22, 56, 56), sf);
                }
                using (var ft = new Font("Segoe UI", 18f, FontStyle.Bold))
                {
                    g.DrawString("3D CAD Studio Installer", ft, Brushes.White, 94, 22);
                }
                using (var fs = new Font("Segoe UI", 9.5f))
                using (var sb = new SolidBrush(Color.FromArgb(148, 163, 184)))
                {
                    g.DrawString("Parametric 3D CAD • OpenCASCADE BRep Kernel • Light/Dark Studio", fs, sb, 96, 58);
                }
            };
            Controls.Add(hero);

            var lblDest = new Label { Text = "Installation Folder:", Location = new Point(24, 122), AutoSize = true, ForeColor = Color.FromArgb(203, 213, 225) };
            Controls.Add(lblDest);

            _txtDir = new TextBox
            {
                Text = InstallerCore.DefaultInstallDir(),
                Location = new Point(24, 146),
                Size = new Size(416, 26),
                BackColor = Color.FromArgb(22, 28, 38),
                ForeColor = Color.White,
                BorderStyle = BorderStyle.FixedSingle,
            };
            Controls.Add(_txtDir);

            _btnBrowse = new Button
            {
                Text = "Browse...",
                Location = new Point(448, 145),
                Size = new Size(88, 27),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.FromArgb(30, 39, 52),
                ForeColor = Color.White,
            };
            _btnBrowse.FlatAppearance.BorderColor = Color.FromArgb(71, 85, 105);
            _btnBrowse.Click += (s, e) =>
            {
                using (var dlg = new FolderBrowserDialog { SelectedPath = _txtDir.Text, Description = "Select install location for 3D CAD" })
                {
                    if (dlg.ShowDialog(this) == DialogResult.OK) _txtDir.Text = dlg.SelectedPath;
                }
            };
            Controls.Add(_btnBrowse);

            _chkDesktop = new CheckBox { Text = "Create Desktop shortcut (3D CAD)", Checked = true, Location = new Point(24, 186), AutoSize = true };
            _chkStartMenu = new CheckBox { Text = "Create Start Menu shortcut", Checked = true, Location = new Point(24, 212), AutoSize = true };
            _chkLaunch = new CheckBox { Text = "Launch 3D CAD Studio after install finishes", Checked = true, Location = new Point(24, 238), AutoSize = true };
            Controls.Add(_chkDesktop);
            Controls.Add(_chkStartMenu);
            Controls.Add(_chkLaunch);

            _lblStatus = new Label { Text = "Ready to install.", Location = new Point(24, 278), Size = new Size(512, 22), ForeColor = Color.FromArgb(148, 163, 184) };
            Controls.Add(_lblStatus);

            _bar = new ProgressBar { Location = new Point(24, 304), Size = new Size(512, 18), Minimum = 0, Maximum = 100 };
            Controls.Add(_bar);

            _btnInstall = new Button
            {
                Text = "Install 3D CAD",
                Location = new Point(316, 338),
                Size = new Size(124, 32),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.FromArgb(255, 122, 24),
                ForeColor = Color.White,
                Font = new Font("Segoe UI", 9.5f, FontStyle.Bold),
            };
            _btnInstall.FlatAppearance.BorderSize = 0;
            _btnInstall.Click += OnInstallClicked;
            Controls.Add(_btnInstall);

            _btnCancel = new Button
            {
                Text = "Cancel",
                Location = new Point(448, 338),
                Size = new Size(88, 32),
                FlatStyle = FlatStyle.Flat,
                BackColor = Color.FromArgb(30, 39, 52),
                ForeColor = Color.White,
            };
            _btnCancel.FlatAppearance.BorderColor = Color.FromArgb(71, 85, 105);
            _btnCancel.Click += (s, e) => Close();
            Controls.Add(_btnCancel);
        }

        private async void OnInstallClicked(object sender, EventArgs e)
        {
            if (_finished)
            {
                string exe = Path.Combine(_txtDir.Text.Trim(), "3D CAD.exe");
                if (File.Exists(exe)) Process.Start(new ProcessStartInfo(exe) { UseShellExecute = true });
                Close();
                return;
            }

            string target = _txtDir.Text.Trim();
            if (string.IsNullOrEmpty(target))
            {
                MessageBox.Show(this, "Please select an installation directory.", "3D CAD Setup", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            _btnInstall.Enabled = false;
            _btnBrowse.Enabled = false;
            _txtDir.Enabled = false;
            bool desk = _chkDesktop.Checked;
            bool start = _chkStartMenu.Checked;
            bool launch = _chkLaunch.Checked;

            try
            {
                await Task.Run(() =>
                {
                    InstallerCore.PerformInstall(target, desk, start, true, false, (pct, msg) =>
                    {
                        BeginInvoke((Action)(() =>
                        {
                            _bar.Value = Math.Max(0, Math.Min(100, pct));
                            _lblStatus.Text = msg;
                        }));
                    });
                });

                _finished = true;
                _btnCancel.Text = "Close";
                if (launch)
                {
                    string exe = Path.Combine(target, "3D CAD.exe");
                    if (File.Exists(exe)) Process.Start(new ProcessStartInfo(exe) { UseShellExecute = true });
                    Close();
                }
                else
                {
                    _btnInstall.Text = "Launch Now";
                    _btnInstall.Enabled = true;
                }
            }
            catch (Exception ex)
            {
                _lblStatus.Text = "Installation failed.";
                _btnInstall.Enabled = true;
                _btnBrowse.Enabled = true;
                _txtDir.Enabled = true;
                MessageBox.Show(this, ex.ToString(), "3D CAD Setup Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }
    }

    static class Program
    {
        [STAThread]
        static int Main(string[] args)
        {
            bool silent = false;
            bool desk = true;
            bool start = true;
            bool reg = true;
            bool skipVenv = false;
            string dir = InstallerCore.DefaultInstallDir();

            foreach (string a in args)
            {
                if (a.Equals("--silent", StringComparison.OrdinalIgnoreCase) || a.Equals("/S", StringComparison.OrdinalIgnoreCase))
                    silent = true;
                else if (a.StartsWith("--dir=", StringComparison.OrdinalIgnoreCase))
                    dir = a.Substring(6).Trim('"');
                else if (a.Equals("--no-shortcuts", StringComparison.OrdinalIgnoreCase))
                { desk = false; start = false; }
                else if (a.Equals("--no-registry", StringComparison.OrdinalIgnoreCase))
                    reg = false;
                else if (a.Equals("--skip-venv", StringComparison.OrdinalIgnoreCase))
                    skipVenv = true;
            }

            if (silent)
            {
                try
                {
                    InstallerCore.PerformInstall(dir, desk, start, reg, skipVenv, (p, m) => { });
                    return 0;
                }
                catch
                {
                    return 1;
                }
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new SetupForm());
            return 0;
        }
    }
}
'''


_APP_MANIFEST = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <assemblyIdentity version="1.0.0.0" processorArchitecture="*" name="3DCADStudio" type="win32"/>
  <description>3D CAD Studio</description>
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3">
    <security>
      <requestedPrivileges>
        <requestedExecutionLevel level="asInvoker" uiAccess="false"/>
      </requestedPrivileges>
    </security>
  </trustInfo>
</assembly>
'''


def compile_executables() -> tuple[Path, Path]:
    """Generate icon, manifest, payload zip, `3D CAD.exe`, and `3D CAD Setup.exe`."""
    csc = _find_csc()
    generate_icon()
    build_payload_zip()

    manifest_path = BUILD_DIR / "app.manifest"
    manifest_path.write_text(_APP_MANIFEST, encoding="utf-8")

    launcher_cs = BUILD_DIR / "Launcher.cs"
    launcher_cs.write_text(_LAUNCHER_CS, encoding="utf-8")
    subprocess.run(
        [
            str(csc),
            "/nologo",
            "/optimize+",
            "/target:winexe",
            f"/win32icon:{ICO_PATH}",
            f"/win32manifest:{manifest_path}",
            f"/out:{LAUNCHER_EXE}",
            "/reference:System.Windows.Forms.dll",
            str(launcher_cs),
        ],
        check=True,
    )

    installer_cs = BUILD_DIR / "Installer.cs"
    installer_cs.write_text(_INSTALLER_CS, encoding="utf-8")
    subprocess.run(
        [
            str(csc),
            "/nologo",
            "/optimize+",
            "/target:winexe",
            f"/win32icon:{ICO_PATH}",
            f"/win32manifest:{manifest_path}",
            f"/out:{INSTALLER_EXE}",
            f"/resource:{PAYLOAD_ZIP},cad_payload.zip",
            f"/resource:{LAUNCHER_EXE},cad_launcher.exe",
            "/reference:System.Windows.Forms.dll",
            "/reference:System.Drawing.dll",
            "/reference:System.IO.Compression.dll",
            "/reference:System.IO.Compression.FileSystem.dll",
            str(installer_cs),
        ],
        check=True,
    )
    return LAUNCHER_EXE, INSTALLER_EXE


if __name__ == "__main__":
    app_exe, setup_exe = compile_executables()
    print(f"Built launcher:  {app_exe} ({app_exe.stat().st_size:,} bytes)")
    print(f"Built installer: {setup_exe} ({setup_exe.stat().st_size:,} bytes)")
