import subprocess
import shutil
import tempfile
import os
from core.exceptions import RenderingEngineNotFoundError

class HeadlessBrowserPDFRenderer:
    CANDIDATE_BINARIES = [
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"
    ]

    def _get_binary(self) -> str:
        for b in self.CANDIDATE_BINARIES:
            if shutil.which(b) or os.path.exists(b):
                return b
        raise RenderingEngineNotFoundError(
            "Neither Google Chrome nor Microsoft Edge was found on the system host. "
            "Please ensure a Chromium-based browser is installed."
        )

    def render(self, html_content: str) -> bytes:
        binary_path = self._get_binary()
        with tempfile.TemporaryDirectory() as tmp_dir:
            in_path = os.path.join(tmp_dir, "input.html")
            out_path = os.path.join(tmp_dir, "output.pdf")

            with open(in_path, "w", encoding="utf-8") as f:
                f.write(html_content)

            cmd = [
                binary_path,
                "--headless=new",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                f"--user-data-dir={os.path.join(tmp_dir, 'chrome-profile')}",
                "--no-pdf-header-footer",
                "--run-all-compositor-stages-before-draw",
                f"--print-to-pdf={out_path}",
                in_path
            ]
            if os.environ.get("RESUME_CONTAINER_CHROMIUM") == "1":
                cmd.insert(1, "--no-sandbox")
            try:
                result = subprocess.run(cmd, capture_output=True, check=False, timeout=35)
            except subprocess.TimeoutExpired as error:
                raise RuntimeError("Browser print timed out.") from error
            if result.returncode != 0 or not os.path.exists(out_path):
                raise RuntimeError(f"Browser print failed: {result.stderr.decode('utf-8', errors='ignore')}")

            with open(out_path, "rb") as f:
                return f.read()
