import asyncio
import os
from typing import Tuple

from settings import Settings


class ObfuscationError(Exception):
    pass


async def _run_cmd(args: list[str]) -> Tuple[int, bytes, bytes]:
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            return 124, b"", b"Timeout"
        return proc.returncode or 0, stdout or b"", stderr or b""
    except NotImplementedError:
        import subprocess

        def run_blocking(cmd):
            return subprocess.run(cmd, capture_output=True, text=False, timeout=30)

        completed = await asyncio.to_thread(run_blocking, args)
        return completed.returncode, completed.stdout or b"", completed.stderr or b""


async def obfuscate_with_powercrypt(temp_ps1_path: str) -> str:
    """Run PowerCrypt.exe to obfuscate content of the given temporary .ps1 file.

    Returns obfuscated text on success or raises ObfuscationError on failures.
    Requires: Windows host and Settings.powercrypt_path to a valid PowerCrypt.exe
    """
    if os.name != "nt":
        raise ObfuscationError(
            "Obfuscation is only supported on Windows hosts (PowerCrypt is a Windows executable)."
        )

    exe_path = Settings.powercrypt_path
    if not exe_path or not os.path.isabs(exe_path) or not os.path.exists(exe_path):
        raise ObfuscationError(
            "PowerCrypt path is not configured or not found. Set 'powercrypt_path' in settings.py to the full path of PowerCrypt.exe."
        )

    rc, out, err = await _run_cmd([exe_path, temp_ps1_path])
    if rc != 0:
        raise ObfuscationError(
            f"PowerCrypt failed (rc={rc}). {(err or b'').decode('utf-8', 'replace')}"
        )

    root, ext = os.path.splitext(temp_ps1_path)
    if not ext:
        ext = ".ps1"
    obf_path = f"{root}_obf{ext}"

    def _read_text(fp: str) -> str:
        try:
            with open(fp, "r", encoding="utf-8") as f:
                return f.read()
        except UnicodeDecodeError:
            with open(fp, "r", encoding="latin-1") as f:
                return f.read()

    if os.path.exists(obf_path):
        try:
            obf_text = _read_text(obf_path).strip()
        finally:
            try:
                os.unlink(obf_path)
            except Exception:
                pass
        if not obf_text:
            raise ObfuscationError("PowerCrypt created an empty obfuscated file")
        return obf_text

    stdout_text = (out or b"").decode("utf-8", errors="replace")
    candidate = None
    for line in stdout_text.splitlines()[::-1]:
        s = line.strip().replace("\\", "/")
        if s.endswith("_obf.ps1"):
            candidate = line.strip()
            break
    if candidate and os.path.exists(candidate):
        try:
            obf_text = _read_text(candidate).strip()
        finally:
            try:
                os.unlink(candidate)
            except Exception:
                pass
        if not obf_text:
            raise ObfuscationError("PowerCrypt output file was empty")
        return obf_text

    if stdout_text and not stdout_text.lower().endswith(".ps1"):
        return stdout_text.strip()

    raise ObfuscationError(
        "PowerCrypt did not produce an obfuscated file. Ensure the tool is configured correctly."
    )
