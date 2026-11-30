$ErrorActionPreference = 'Stop'
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class SundayCapture {
    [DllImport("user32.dll", SetLastError = true)]
    public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
}
'@
$previous = [SundayCapture]::SetThreadDpiAwarenessContext([IntPtr](-4))
if ($previous -eq [IntPtr]::Zero) { throw 'Per-monitor DPI awareness unavailable.' }
try {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    foreach ($display in [System.Windows.Forms.Screen]::AllScreens) {
        $bounds = $display.Bounds
        $bitmap = [System.Drawing.Bitmap]::new($bounds.Width, $bounds.Height,
            [System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
        try {
            $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
            try {
                $graphics.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty,
                    $bounds.Size, [System.Drawing.CopyPixelOperation]::SourceCopy)
            } finally { $graphics.Dispose() }
            $stream = [System.IO.MemoryStream]::new()
            try {
                $bitmap.Save($stream, [System.Drawing.Imaging.ImageFormat]::Png)
                [Console]::WriteLine([Convert]::ToBase64String($stream.ToArray()))
            } finally { $stream.Dispose() }
        } finally { $bitmap.Dispose() }
    }
} finally { [void][SundayCapture]::SetThreadDpiAwarenessContext($previous) }
