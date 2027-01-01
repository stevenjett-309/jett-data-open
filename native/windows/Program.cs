using System.Diagnostics;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text.Json;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace JettData;

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        bool smoke = args.Contains("--smoke-test");
        using var mutex = new Mutex(true, "Local\\JETT-DATA-" + WindowsIdentity.GetCurrent().User?.Value + (smoke ? "-smoke" : ""), out bool first);
        if (!first) { var old = FindWindow(null, "JETT DATA"); if (old != 0) { ShowWindow(old, 9); SetForegroundWindow(old); } return 0; }
        try
        {
            using var form = new MainForm(smoke);
            Application.Run(form);
            return form.ExitCode;
        }
        catch (Exception error)
        {
            var log = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "JETT DATA", "startup-error.txt");
            Directory.CreateDirectory(Path.GetDirectoryName(log)!); File.WriteAllText(log, error.ToString());
            if (smoke) File.WriteAllText(Path.Combine(AppContext.BaseDirectory, "windows-smoke-error.txt"), error.ToString());
            else MessageBox.Show("JETT DATA 未能启动。请查看日志：\n" + log, "JETT DATA");
            return 1;
        }
    }
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern nint FindWindow(string? type, string title);
    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(nint window);
    [DllImport("user32.dll")] private static extern bool ShowWindow(nint window, int mode);
}

internal sealed class MainForm : Form
{
    private readonly string root = AppContext.BaseDirectory;
    private readonly string appRoot, supportRoot, dataRoot, address, pipe, dialogToken;
    private readonly bool smoke;
    private readonly WebView2 web = new() { Dock = DockStyle.Fill, Visible = false };
    private readonly Label status = new() { Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleCenter, Font = new Font("Segoe UI", 16) };
    private readonly HttpClient http = new(new HttpClientHandler { UseProxy = false }) { Timeout = TimeSpan.FromSeconds(3) };
    private readonly WindowsJob workerJob = new();
    private readonly NativeDialogs dialogs;
    private Process? backend;
    private bool allowClose, closing;
    public int ExitCode { get; private set; }

    public MainForm(bool smoke)
    {
        this.smoke = smoke;
        appRoot = Environment.GetEnvironmentVariable("JETT_APP_ROOT") ?? Path.Combine(root, "app");
        var testRoot = Path.Combine(Path.GetTempPath(), "JETT-Windows-Smoke-" + Guid.NewGuid().ToString("N"));
        supportRoot = smoke ? Path.Combine(testRoot, "support") : Environment.GetEnvironmentVariable("JETT_SUPPORT_ROOT") ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "JETT DATA");
        dataRoot = smoke ? Path.Combine(testRoot, "比赛数据") : Environment.GetEnvironmentVariable("JETT_DATA_ROOT") ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "JETT比赛数据");
        address = "http://127.0.0.1:" + (smoke ? "18976" : "8765") + "/";
        Directory.CreateDirectory(supportRoot); Directory.CreateDirectory(dataRoot);
        pipe = "jett-" + Environment.ProcessId + "-" + Guid.NewGuid().ToString("N");
        dialogToken = Convert.ToHexString(RandomNumberGenerator.GetBytes(32));
        dialogs = new NativeDialogs(this, pipe, dialogToken, smoke);
        Text = "JETT DATA"; Width = 1380; Height = 900; MinimumSize = new Size(960, 640); StartPosition = FormStartPosition.CenterScreen;
        Icon = Icon.ExtractAssociatedIcon(Environment.ProcessPath!);
        Controls.Add(web); Controls.Add(status); status.Text = "正在启动 JETT DATA…";
        Shown += async (_, _) => await StartAsync();
        FormClosing += (_, e) => { if (!allowClose) { e.Cancel = true; if (!closing) _ = CloseAsync(); } };
        FormClosed += (_, _) => { dialogs.Dispose(); workerJob.Dispose(); backend?.Dispose(); http.Dispose(); };
    }
    private async Task StartAsync()
    {
        try
        {
            dialogs.Start();
            await EnsureWebViewRuntimeAsync();
            if (await HealthyAsync()) throw new IOException("JETT 本地服务已在运行，请先关闭旧窗口后重新打开。");
            var python = Environment.GetEnvironmentVariable("JETT_PYTHON") ?? Path.Combine(root, "runtime", "python", "python.exe");
            var start = new ProcessStartInfo(python) { WorkingDirectory = appRoot, UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
            foreach (var argument in new[] { "-X", "utf8", Path.Combine(appRoot, "desktop_app.py"), "--port", smoke ? "18976" : "8765" }) start.ArgumentList.Add(argument);
            start.Environment["JETT_DATA_ROOT"] = dataRoot; start.Environment["JETT_SUPPORT_ROOT"] = supportRoot;
            start.Environment["JETT_DIALOG_PIPE"] = pipe; start.Environment["JETT_DIALOG_TOKEN"] = dialogToken;
            start.Environment["PYTHONUTF8"] = "1"; start.Environment["PYTHONUNBUFFERED"] = "1"; start.Environment["PYTHONDONTWRITEBYTECODE"] = "1";
            // Keep the read-only model separate from user data and the writable analysis cache.
            if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("JETT_VISION_ROOT")))
                start.Environment["JETT_VISION_ROOT"] = Path.Combine(root, "runtime", "analytics-runtime");
            start.Environment["JETT_NODE"] = Path.Combine(root, "runtime", "node", "node.exe");
            start.Environment["JETT_NODE_MODULES"] = Path.Combine(root, "runtime", "node", "node_modules");
            start.Environment["NODE_PATH"] = start.Environment["JETT_NODE_MODULES"];
            start.Environment["PLAYWRIGHT_BROWSERS_PATH"] = Path.Combine(root, "runtime", "playwright-browsers");
            start.Environment["JETT_FFMPEG"] = Path.Combine(root, "runtime", "ffmpeg", "bin", "ffmpeg.exe");
            start.Environment["JETT_FFPROBE"] = Path.Combine(root, "runtime", "ffmpeg", "bin", "ffprobe.exe");
            start.Environment["IMAGEIO_FFMPEG_EXE"] = start.Environment["JETT_FFMPEG"];
            backend = new Process { StartInfo = start, EnableRaisingEvents = true };
            backend.OutputDataReceived += (_, e) => { if (e.Data is not null) Log(e.Data); };
            backend.ErrorDataReceived += (_, e) => { if (e.Data is not null) Log(e.Data); };
            backend.Start();
            try { workerJob.Attach(backend); } catch { backend.Kill(entireProcessTree: true); throw; }
            backend.BeginOutputReadLine(); backend.BeginErrorReadLine();
            for (int i = 0; i < 100 && !await HealthyAsync(); i++)
            { if (backend.HasExited) throw new IOException("本地服务未能启动，请查看运行日志。"); await Task.Delay(200); }
            if (!await HealthyAsync()) throw new TimeoutException("本地服务启动超时。");
            var environment = await CoreWebView2Environment.CreateAsync(userDataFolder: Path.Combine(supportRoot, "WebView2"), options: new CoreWebView2EnvironmentOptions(smoke ? "--disable-gpu" : null));
            await web.EnsureCoreWebView2Async(environment);
            web.CoreWebView2.Settings.AreDevToolsEnabled = false;
            web.CoreWebView2.Settings.AreDefaultContextMenusEnabled = false;
            web.CoreWebView2.NavigationStarting += (_, e) => { if (!e.Uri.StartsWith(address, StringComparison.OrdinalIgnoreCase) && e.Uri != "about:blank") { e.Cancel = true; OpenExternal(e.Uri); } };
            web.CoreWebView2.NewWindowRequested += (_, e) => { e.Handled = true; OpenExternal(e.Uri); };
            web.CoreWebView2.ProcessFailed += (_, e) =>
            {
                Log("WebView2 process: " + e.ProcessFailedKind);
                if (closing) return;
                try { web.Reload(); } catch (Exception error) { Log(error.ToString()); status.Text = "页面未能恢复，请关闭窗口后重新打开。已保存的记录仍在本机。"; status.Visible = true; web.Visible = false; }
            };
            await web.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync("window.__jettErrors=[];addEventListener('error',e=>window.__jettErrors.push(String(e.message||e.target?.src||'resource error')),true);addEventListener('unhandledrejection',e=>window.__jettErrors.push(String(e.reason)));window.webkit={messageHandlers:{jettPreferences:{postMessage:value=>chrome.webview.postMessage({kind:'preferences',value})}}};");
            web.CoreWebView2.WebMessageReceived += (_, e) => { try { using var body = JsonDocument.Parse(e.WebMessageAsJson); if (body.RootElement.GetProperty("kind").GetString() == "preferences") BackColor = body.RootElement.GetProperty("value").GetProperty("theme").GetString() == "dark" ? Color.FromArgb(20, 24, 30) : Color.White; } catch (Exception) { } };
            web.CoreWebView2.NavigationCompleted += async (_, e) => { if (e.IsSuccess) { status.Visible = false; web.Visible = true; web.Focus(); if (smoke) await SmokeAsync(python); } };
            web.CoreWebView2.Navigate(address);
        }
        catch (Exception error) { Log(error.ToString()); status.Text = "JETT DATA 启动失败\n\n" + error.Message + "\n\n日志：" + Path.Combine(supportRoot, "app-launcher.log"); ExitCode = 1; if (smoke) { File.WriteAllText(Path.Combine(root, "windows-smoke-error.txt"), error.ToString()); allowClose = true; Close(); } }
    }
    private async Task EnsureWebViewRuntimeAsync()
    {
        try { _ = CoreWebView2Environment.GetAvailableBrowserVersionString(); return; } catch (WebView2RuntimeNotFoundException) { }
        status.Text = "正在准备桌面组件…";
        var path = Path.Combine(root, "WebView2RuntimeInstallerX64.exe");
        if (!File.Exists(path)) throw new IOException("缺少 WebView2 桌面组件，请使用完整安装包。");
        using var installer = Process.Start(new ProcessStartInfo(path, "/silent /install") { UseShellExecute = false, CreateNoWindow = true })!;
        await installer.WaitForExitAsync();
        if (installer.ExitCode is not (0 or 3010)) throw new IOException("桌面组件未能安装，请重试。");
    }
    private async Task<bool> HealthyAsync()
    {
        try { using var doc = JsonDocument.Parse(await http.GetStringAsync(address + "api/health")); return doc.RootElement.GetProperty("ok").GetBoolean() && doc.RootElement.GetProperty("app").GetString() == "JETT篮球桌面软件"; } catch { return false; }
    }
    private async Task SmokeAsync(string python)
    {
        try
        {
            string ready = "false";
            for (int i = 0; i < 100 && ready != "true"; i++) { ready = await web.ExecuteScriptAsync("Boolean(window.JETTHome && document.querySelectorAll('.jh-quick .jett-sport-mode-icon').length===21)"); await Task.Delay(100); }
            using (var preview = File.Create(Path.Combine(root, "windows-ui.png")))
                await web.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, preview);
            if (ready != "true") throw new IOException("Windows UI did not initialize: " + await web.ExecuteScriptAsync("({url:location.href,home:typeof window.JETTHome,icons:document.querySelectorAll('.jh-quick .jett-sport-mode-icon').length,errors:window.__jettErrors,text:document.body.innerText.slice(0,1000)})"));
            var start = new ProcessStartInfo(python) { WorkingDirectory = appRoot, UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
            foreach (var pair in backend!.StartInfo.Environment) start.Environment[pair.Key] = pair.Value;
            foreach (var arg in new[] { "-X", "utf8", "-c", "from src.analytics_vision import MODEL, check_model, runtime_path; from pathlib import Path; check_model(runtime_path(Path.cwd()) / MODEL); from src.windows_dialogs import choose; assert choose('logo','Windows Logo QA') is None; print('native_dialog_cancel_ok')" }) start.ArgumentList.Add(arg);
            using var test = Process.Start(start)!; var output = test.StandardOutput.ReadToEndAsync(); var errors = test.StandardError.ReadToEndAsync();
            await test.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(25));
            if (test.ExitCode != 0 || !(await output).Contains("native_dialog_cancel_ok")) throw new IOException(await errors);
            File.WriteAllText(Path.Combine(root, "windows-smoke.json"), JsonSerializer.Serialize(new { ui = true, mode_icons = 21, native_dialog_cancel = true, health = true }));
            ExitCode = 0;
        }
        catch (Exception error) { Log(error.ToString()); File.WriteAllText(Path.Combine(root, "windows-smoke-error.txt"), error.ToString()); ExitCode = 1; }
        finally { allowClose = true; Close(); }
    }
    private async Task CloseAsync()
    {
        closing = true;
        web.Enabled = false;
        try
        {
            using var doc = JsonDocument.Parse(await http.GetStringAsync(address + "api/status"));
            if (doc.RootElement.GetProperty("job").GetProperty("running").GetBoolean() && MessageBox.Show(this, "正在生成数据，退出会中断当前任务。是否退出？", "JETT DATA", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
            if (web.CoreWebView2 is not null)
            {
                var result = await web.CoreWebView2.CallDevToolsProtocolMethodAsync("Runtime.evaluate", JsonSerializer.Serialize(new { expression = "(async()=>{await window.JETTNativeFlush?.();await window.JETTRecordModel?.flush?.();return true})()", awaitPromise = true, returnByValue = true })).WaitAsync(TimeSpan.FromSeconds(15));
                using var saved = JsonDocument.Parse(result);
                if (saved.RootElement.TryGetProperty("exceptionDetails", out _)) throw new IOException("最后一次记录未能保存。");
            }
        }
        catch (Exception error)
        {
            Log(error.Message);
            if (web.Visible && MessageBox.Show(this, "保存尚未完成，直接退出可能丢失最后一次修改。是否仍要退出？", "JETT DATA", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
        }
        finally { closing = false; web.Enabled = true; }
        allowClose = true; Close();
    }
    private void Log(string text)
    {
        try { lock (http) File.AppendAllText(Path.Combine(supportRoot, "app-launcher.log"), DateTimeOffset.Now + " " + text + Environment.NewLine); } catch (IOException) { }
    }
    private void OpenExternal(string uri)
    {
        try { if (Uri.TryCreate(uri, UriKind.Absolute, out var parsed) && parsed.Scheme is "https" or "http") Process.Start(new ProcessStartInfo(uri) { UseShellExecute = true }); } catch (Exception error) { Log(error.Message); }
    }
}
