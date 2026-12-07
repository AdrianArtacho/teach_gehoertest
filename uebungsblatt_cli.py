#!/usr/bin/env python3
"""Generate and validate a complete set before replacing published outputs."""
from __future__ import annotations

import argparse
import copy
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from pdf_export import export_pdfs, pdf_options

try:
    import yaml
except ImportError:
    print("PyYAML is required. Install with: pip install -r requirements.txt", file=sys.stderr)
    sys.exit(1)

HERE = Path(__file__).resolve().parent
SECTIONS = {
    "scales": ("generate_scales.py", "Hoeren_scales"),
    "intervals": ("generate_intervals.py", "Hoeren_intervals"),
    "chords": ("generate_chords.py", "Hoeren_chords"),
    "rhythms": ("generate_rhythms.py", "Hoeren_rhythm"),
}
LIST_OPTIONS = {
    "scales": {"accidental_tags", "accidentals", "placeholders", "anchors"},
    "intervals": {"set", "accidental_tags"},
    "chords": {"triads"},
    "rhythms": set(),
}
VALUE_OPTIONS = {
    "scales": {"alter_count", "alter_ratio", "hide_articulations", "target_voice",
               "target_staff", "force_anchors_natural"},
    "intervals": {"direction", "position_tag", "position", "on_unsatisfiable"},
    "chords": {"inversion"},
    "rhythms": {"note_prob"},
}


def load_cfg(path: Path) -> dict:
    with path.open(encoding="utf-8") as source:
        cfg = yaml.safe_load(source)
    if not isinstance(cfg, dict):
        raise ValueError("Configuration must be a YAML mapping")
    return cfg


def apply_profile(cfg: dict, profile_name: str | None) -> dict:
    merged = copy.deepcopy(cfg)
    if not profile_name:
        return merged
    profiles = cfg.get("profiles", {})
    if not isinstance(profiles, dict) or profile_name not in profiles:
        raise ValueError(f"Unknown profile: {profile_name}")
    profile = profiles[profile_name]
    if not isinstance(profile, dict):
        raise ValueError(f"Profile {profile_name} must be a mapping")
    for key, value in profile.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key].update(value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def section_arguments(section: str, values: dict) -> list[str]:
    if not isinstance(values, dict):
        raise ValueError(f"{section} settings must be a mapping")
    unknown = set(values) - LIST_OPTIONS[section] - VALUE_OPTIONS[section]
    if unknown:
        raise ValueError(f"Unknown {section} settings: {', '.join(sorted(unknown))}")
    args = []
    for key, value in values.items():
        if key == "accidentals" and "accidental_tags" in values:
            continue
        if key == "position" and "position_tag" in values:
            raise ValueError("Use intervals.position_tag or intervals.position, not both")
        option = "position_tag" if key == "position" else key
        if key in LIST_OPTIONS[section]:
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                raise ValueError(f"{section}.{key} must be a list of strings")
            value = ",".join(value)
        elif isinstance(value, bool):
            value = str(value).lower()
        elif value is None or isinstance(value, (dict, list)):
            raise ValueError(f"Invalid value for {section}.{key}")
        else:
            value = str(value)
        if option in {"direction", "position_tag", "inversion", "on_unsatisfiable"}:
            value = value.lower()
        args.extend(["--" + option.replace("_", "-"), value])
    return args


def generate(config_path: Path, profile_name: str | None = None, *,
             pdf: bool | None = None, musescore: str | None = None) -> list[Path]:
    config_path = config_path.resolve()
    cfg = apply_profile(load_cfg(config_path), profile_name)
    unknown = set(cfg) - {"outdir", "seed", "what", "inputs", "worksheet", "profiles", "pdf", *SECTIONS}
    if unknown:
        raise ValueError(f"Unknown configuration settings: {', '.join(sorted(unknown))}")
    if cfg.get("what", "all") != "all":
        raise ValueError("what must be 'all'; select sections using inputs")
    render_options = pdf_options(cfg.get("pdf"), config_path.parent,
                                 enabled=pdf, musescore=musescore)
    seed = cfg.get("seed")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int)):
        raise ValueError("seed must be an integer")
    inputs = cfg.get("inputs", {})
    worksheet = cfg.get("worksheet", {})
    if not isinstance(inputs, dict) or not inputs or set(inputs) - SECTIONS.keys():
        raise ValueError("inputs must map supported section names to template paths")
    if not isinstance(worksheet, dict) or set(worksheet) - SECTIONS.keys():
        raise ValueError("worksheet must map supported section names to hide or delete")
    for section, action in worksheet.items():
        if action not in {"hide", "delete"}:
            raise ValueError(f"worksheet.{section} must be hide or delete")
    jobs = []
    for section, (script, stem) in SECTIONS.items():
        options = section_arguments(section, cfg.get(section, {}))
        path = inputs.get(section)
        if path is None:
            continue
        if not isinstance(path, str) or not path.strip():
            raise ValueError(f"inputs.{section} must be a nonempty path")
        source = (config_path.parent / path).resolve()
        if not source.is_file():
            raise ValueError(f"Template does not exist: {source}")
        jobs.append((section, script, stem, source, options))
    if not jobs:
        raise ValueError("At least one input template is required")
    out_setting = cfg.get("outdir", "OUT")
    if not isinstance(out_setting, str) or not out_setting.strip():
        raise ValueError("outdir must be a nonempty path")
    outdir = (config_path.parent / out_setting).resolve()
    destinations = {outdir / f"{stem}{suffix}.musicxml" for _, _, stem, _, _ in jobs
                    for suffix in ("", "_arbeitsblatt")}
    if any(source in destinations for _, _, _, source, _ in jobs):
        raise ValueError("Output files must not overwrite input templates")
    outdir.parent.mkdir(parents=True, exist_ok=True)
    written = []
    with tempfile.TemporaryDirectory(prefix=".gehoertest-", dir=outdir.parent) as temp:
        stage = Path(temp)
        for section, script, stem, source, options in jobs:
            solution = stage / f"{stem}.musicxml"
            command = [sys.executable, str(HERE / script), "--input", str(source),
                       "--output", str(solution), *options]
            if seed is not None:
                command.extend(["--seed", str(seed)])
            if profile_name:
                command.extend(["--profile-name", profile_name])
            subprocess.run(command, check=True)
            student = stage / f"{stem}_arbeitsblatt.musicxml"
            worksheet_command = [sys.executable, str(HERE / "make_arbeitsblatt.py"),
                                 "--mode", section, "--action", worksheet.get(section, "hide"),
                                 "--input", str(solution), "--output", str(student)]
            if section == "scales":
                prompt_options = {key: value for key, value in cfg.get("scales", {}).items()
                                  if key in {"anchors", "target_voice", "target_staff"}}
                worksheet_command.extend(section_arguments("scales", prompt_options))
            subprocess.run(worksheet_command, check=True)
            written.extend([solution.name, student.name])
        pdfs = export_pdfs([stage / name for name in written], render_options)
        # Refreshing XML invalidates prior PDFs for those sections and any bundle.
        # Compute known stale names before extending the list of new files.
        stale_pdfs = {str(Path(name).with_suffix(".pdf")) for name in written}
        stale_pdfs.update({"Hoeren_arbeitsblatt.pdf", "Hoeren_loesungen.pdf"})
        stale_pdfs.difference_update(path.name for path in pdfs)
        written.extend(path.name for path in pdfs)
        # A failed generator or renderer never changes previous output.
        outdir.mkdir(parents=True, exist_ok=True)
        for name in written:
            os.replace(stage / name, outdir / name)
        for name in stale_pdfs:
            (outdir / name).unlink(missing_ok=True)
    return [outdir / name for name in written]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--profile")
    pdf_group = parser.add_mutually_exclusive_group()
    pdf_group.add_argument("--pdf", dest="pdf", action="store_true", default=None,
                           help="Also export individual and combined PDFs using MuseScore")
    pdf_group.add_argument("--no-pdf", dest="pdf", action="store_false",
                           help="Generate MusicXML only, overriding the YAML PDF setting")
    parser.add_argument("--musescore", help="MuseScore converter executable path or command")
    args = parser.parse_args()
    try:
        outputs = generate(args.config, args.profile, pdf=args.pdf, musescore=args.musescore)
    except (ValueError, yaml.YAMLError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Generation failed: {error}\nPrevious output files were preserved.\n")
    except OSError as error:
        parser.exit(1, f"File operation failed: {error}\n")
    print(f"Done. {len(outputs)} files saved to {outputs[0].parent}")


if __name__ == "__main__":
    main()
