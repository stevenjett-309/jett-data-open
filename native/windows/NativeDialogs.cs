using System.IO.Pipes;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace JettData;

internal sealed class NativeDialogs(Form owner, string pipeName, string token, bool smoke) : IDisposable
{
    private readonly CancellationTokenSource stopped = new();
    public void Start() => _ = Task.Run(ServeAsync);
    private async Task ServeAsync()
    {
        while (!stopped.IsCancellationRequested)
        {
            try
            {
                using var pipe = new NamedPipeServerStream(pipeName, PipeDirection.InOut, 1,
                    PipeTransmissionMode.Byte, PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
                await pipe.WaitForConnectionAsync(stopped.Token);
                using var reader = new StreamReader(pipe, new UTF8Encoding(false), false, 4096, true);
                using var writer = new StreamWriter(pipe, new UTF8Encoding(false), 4096, true) { AutoFlush = true };
                var line = await reader.ReadLineAsync(stopped.Token);
                using var doc = JsonDocument.Parse(line ?? "{}");
                var input = doc.RootElement;
                var supplied = input.GetProperty("token").GetString() ?? "";
                if (!CryptographicOperations.FixedTimeEquals(Encoding.UTF8.GetBytes(supplied), Encoding.UTF8.GetBytes(token)))
                { await writer.WriteLineAsync("{\"error\":\"File selection authorization failed.\"}"); continue; }
                var kind = input.GetProperty("kind").GetString() ?? "";
                var prompt = input.GetProperty("prompt").GetString() ?? "JETT DATA";
                var completion = new TaskCompletionSource<string[]?>(TaskCreationOptions.RunContinuationsAsynchronously);
                owner.BeginInvoke((Action)(() =>
                {
                    try { completion.SetResult(Pick(kind, prompt)); }
                    catch (Exception) { completion.SetException(new IOException("Unable to open file selection.")); }
                }));
                var paths = await completion.Task.WaitAsync(stopped.Token);
                await writer.WriteLineAsync(JsonSerializer.Serialize(new { paths }));
            }
            catch (OperationCanceledException) { break; }
            catch (Exception) { if (!stopped.IsCancellationRequested) await Task.Delay(200); }
        }
    }
    private string[]? Pick(string kind, string prompt)
    {
        owner.Activate();
        // Native smoke mode verifies a real modal picker and its cancellation path.
        using var timer = new System.Windows.Forms.Timer { Interval = 1200 };
        timer.Tick += (_, _) => { timer.Stop(); SendKeys.SendWait("{ESC}"); };
        if (smoke) timer.Start();
        if (kind == "folder")
        {
            using var folder = new FolderBrowserDialog { Description = prompt, UseDescriptionForTitle = true };
            return folder.ShowDialog(owner) == DialogResult.OK ? [folder.SelectedPath] : null;
        }
        if (kind is not ("videos" or "logo")) throw new ArgumentException("Unknown dialog type.");
        using var file = new OpenFileDialog
        {
            Title = prompt, CheckFileExists = true, RestoreDirectory = true, Multiselect = kind == "videos",
            Filter = kind == "logo" ? "PNG / JPG / SVG|*.png;*.jpg;*.jpeg;*.svg" : "Video|*.mp4;*.mov;*.m4v;*.mkv"
        };
        return file.ShowDialog(owner) == DialogResult.OK ? file.FileNames : null;
    }
    public void Dispose() { stopped.Cancel(); stopped.Dispose(); }
}
