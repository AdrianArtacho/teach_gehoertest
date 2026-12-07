"""Optional MuseScore PDF export and printable student/solution bundles."""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys


class PdfExportError(ValueError):
    """PDF generation failed before publishing the new material set."""


@dataclass(frozen=True)
class PdfOptions:
    enabled: bool = False
    musescore: str | None = None
    combine: bool = True
    timeout: float = 180


def pdf_options(settings, config_dir: Path, *, enabled=None, musescore=None) -> PdfOptions:
    """Validate settings; CLI overrides take precedence over the YAML mapping."""
    if settings is None:
        settings = {}
    if not isinstance(settings, dict):
        raise ValueError("pdf settings must be a mapping")
    unknown = set(settings) - {"enabled", "musescore", "combine", "timeout"}
    if unknown:
        raise ValueError(f"Unknown pdf settings: {', '.join(sorted(unknown))}")
    for key in ("enabled", "combine"):
        if key in settings and not isinstance(settings[key], bool):
            raise ValueError(f"pdf.{key} must be true or false")
    if enabled is not None and not isinstance(enabled, bool):
        raise ValueError("PDF override must be true or false")
    timeout = settings.get("timeout", 180)
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout) or timeout <= 0):
        raise ValueError("pdf.timeout must be a positive number of seconds")
    configured = settings.get("musescore")
    if configured is not None and (not isinstance(configured, str) or not configured.strip()):
        raise ValueError("pdf.musescore must be a nonempty executable path or command")
    if musescore is not None and (not isinstance(musescore, str) or not musescore.strip()):
        raise ValueError("--musescore must be a nonempty executable path or command")
    executable = musescore if musescore is not None else configured
    if executable and ("/" in executable or "\\" in executable):
        path = Path(executable).expanduser()
        # YAML paths belong to the config; command-line paths belong to the caller.
        base = Path.cwd() if musescore is not None else config_dir
        executable = str((base / path).resolve())
    return PdfOptions(
        enabled=settings.get("enabled", False) if enabled is None else enabled,
        musescore=executable,
        combine=settings.get("combine", True),
        timeout=float(timeout),
    )


def find_musescore(explicit: str | None = None) -> str:
    """Locate the converter without starting a GUI or modifying preferences."""
    requested = explicit or os.environ.get("MUSESCORE_PATH")
    if requested:
        candidate = Path(requested).expanduser()
        if candidate.suffix.lower() == ".app":
            candidate = candidate / "Contents/MacOS/mscore"
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate.resolve())
        located = shutil.which(requested)
        if located:
            return located
        raise PdfExportError(
            f"MuseScore executable not found or not executable: {requested}. "
            "Pass --musescore with the executable path, or use --no-pdf."
        )
    for command in ("musescore4", "MuseScore4", "mscore4", "mscore", "musescore", "MuseScore4.exe"):
        located = shutil.which(command)
        if located:
            return located
    candidates = []
    if sys.platform == "darwin":
        candidates.extend([
            Path("/Applications/MuseScore 4.app/Contents/MacOS/mscore"),
            Path.home() / "Applications/MuseScore 4.app/Contents/MacOS/mscore",
        ])
    if os.name == "nt":
        for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if os.environ.get(key):
                base = Path(os.environ[key])
                candidates.extend([
                    base / "MuseScore 4/bin/MuseScore4.exe",
                    base / "MuseScore 4/bin/mscore.exe",
                    base / "Programs/MuseScore 4/bin/MuseScore4.exe",
                ])
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    raise PdfExportError(
        "MuseScore is required for local PDF output. Install MuseScore Studio 4, "
        "pass --musescore /path/to/executable, set MUSESCORE_PATH, or use --no-pdf."
    )


def _pdf_library():
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError as error:
        raise PdfExportError(
            "pypdf is required to validate and combine PDFs. "
            "Install dependencies with: pip install -r requirements.txt"
        ) from error
    return PdfReader, PdfWriter


def validate_pdf(path: Path) -> int:
    """Reject absent, truncated, encrypted, or empty conversion results."""
    PdfReader, _ = _pdf_library()
    try:
        if not path.is_file() or path.stat().st_size < 8:
            raise ValueError("file is missing or empty")
        with path.open("rb") as source:
            if source.read(5) != b"%PDF-":
                raise ValueError("file does not have a PDF header")
            source.seek(0)
            reader = PdfReader(source, strict=True)
            if reader.is_encrypted:
                raise ValueError("file is encrypted")
            count = len(reader.pages)
            if not count:
                raise ValueError("file contains no pages")
            for page in reader.pages:
                if float(page.mediabox.width) <= 0 or float(page.mediabox.height) <= 0:
                    raise ValueError("page has invalid dimensions")
                # Resolve content streams now, while malformed data can still fail the batch.
                contents = page.get_contents()
                if contents is not None:
                    contents.get_data()
            return count
    except Exception as error:
        raise PdfExportError(f"Invalid PDF output {path.name}: {error}") from error


def _merge_pdf_files(paths: list[Path], destination: Path, title: str) -> None:
    PdfReader, PdfWriter = _pdf_library()
    writer = PdfWriter()
    expected_pages = 0
    try:
        for path in paths:
            expected_pages += validate_pdf(path)
            reader = PdfReader(str(path), strict=True)
            writer.append(reader, import_outline=False)
        writer.add_metadata({"/Title": title, "/Producer": "Gehörtest generator"})
        with destination.open("wb") as target:
            writer.write(target)
    except Exception as error:
        raise PdfExportError(f"Could not combine PDFs into {destination.name}: {error}") from error
    finally:
        writer.close()
    if validate_pdf(destination) != expected_pages:
        raise PdfExportError(f"Combined PDF {destination.name} lost pages")


def export_pdfs(xml_paths: list[Path], options: PdfOptions) -> list[Path]:
    """Render staged scores and return individual and optional combined PDFs.

    The caller must pass solution/student pairs in the desired section order.
    All work stays beside those staged XML files until the caller publishes them.
    """
    if not options.enabled:
        return []
    if not xml_paths:
        raise PdfExportError("There are no MusicXML files to render")
    _pdf_library()
    executable = find_musescore(options.musescore)
    paths = [Path(path).resolve() for path in xml_paths]
    stage = paths[0].parent
    if any(path.parent != stage or not path.is_file() for path in paths):
        raise PdfExportError("All PDF inputs must be existing files in the same staging directory")
    outputs = [path.with_suffix(".pdf") for path in paths]
    if len(set(outputs)) != len(outputs):
        raise PdfExportError("PDF output names must be unique")
    job = stage / "musescore-pdf-job.json"
    job.write_text(json.dumps([
        {"in": str(source), "out": str(target)} for source, target in zip(paths, outputs)
    ], indent=2), encoding="utf-8")
    environment = os.environ.copy()
    if sys.platform.startswith("linux") and not environment.get("DISPLAY") and not environment.get("WAYLAND_DISPLAY"):
        environment.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        result = subprocess.run(
            [executable, "-j", str(job)], cwd=stage, env=environment,
            capture_output=True, text=True, timeout=options.timeout, check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise PdfExportError(f"MuseScore PDF conversion timed out after {options.timeout:g} seconds") from error
    except OSError as error:
        raise PdfExportError(f"Could not start MuseScore: {error}") from error
    if result.returncode:
        details = (result.stderr or result.stdout or "no converter diagnostic").strip()[-2000:]
        raise PdfExportError(f"MuseScore PDF conversion failed (exit {result.returncode}): {details}")
    for output in outputs:
        validate_pdf(output)
    if options.combine:
        students = [path for path in outputs if path.stem.endswith("_arbeitsblatt")]
        solutions = [path for path in outputs if not path.stem.endswith("_arbeitsblatt")]
        for selected, name, title in (
            (students, "Hoeren_arbeitsblatt.pdf", "Hören und Notieren - Arbeitsblatt"),
            (solutions, "Hoeren_loesungen.pdf", "Hören und Notieren - Lösungen"),
        ):
            if selected:
                destination = stage / name
                _merge_pdf_files(selected, destination, title)
                outputs.append(destination)
    return outputs
