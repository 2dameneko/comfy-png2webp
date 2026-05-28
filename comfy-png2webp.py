#!/usr/bin/env python3
"""
ComfyUI PNG to WebP Converter

Converts PNG images to WebP while preserving embedded ComfyUI workflows, 
ICC profiles, and original file timestamps. Supports multiprocessing, 
recursive directory scanning, and real-time progress tracking.
"""

import argparse
import json
import os
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from PIL import Image
except ImportError:
    print("Error: The 'Pillow' library is required but not installed.")
    print("Install it via: pip install Pillow")
    sys.exit(1)


def safe_json_load(data: Any) -> Any:
    """Safely parses a JSON string. Returns original data if parsing fails or is already parsed."""
    if isinstance(data, (dict, list)):
        return data
    try:
        return json.loads(data)
    except (json.JSONDecodeError, TypeError):
        return data


def build_comfyui_exif(png_info: Dict[str, Any]) -> Optional[bytes]:
    """
    Extracts ComfyUI metadata from PNG info and formats it for WebP EXIF.
    Maps workflow to EXIF Make (0x010F) and prompt to EXIF Model (0x0110).
    """
    workflow_raw = png_info.get("workflow")
    prompt_raw = png_info.get("prompt")
    
    if not workflow_raw and not prompt_raw:
        return None

    exif = Image.Exif()
    
    # 1. ComfyUI WebP specific tags (Make & Model)
    if workflow_raw:
        exif[0x010f] = f"workflow:{json.dumps(safe_json_load(workflow_raw))}"
    if prompt_raw:
        exif[0x0110] = f"prompt:{json.dumps(safe_json_load(prompt_raw))}"

    # 2. Fallback: UserComment (Standard EXIF tag used by Civitai and older parsers)
    combined = {}
    if workflow_raw:
        combined["workflow"] = safe_json_load(workflow_raw)
    if prompt_raw:
        combined["prompt"] = safe_json_load(prompt_raw)
    
    # EXIF UserComment requires an 8-byte charset header
    exif[0x9286] = b"ASCII\x00\x00\x00" + json.dumps(combined).encode("utf-8")

    return exif.tobytes()


def convert_image(in_path: Path, out_path: Path, settings: Dict[str, Any]) -> None:
    """Opens a PNG, converts it to WebP with metadata, and copies original file timestamps."""
    with Image.open(in_path) as img:
        # Ensure compatible color mode for WebP
        if img.mode not in ("RGB", "RGBA"):
            has_alpha = "transparency" in img.info or img.mode in ("LA", "PA")
            img = img.convert("RGBA" if has_alpha else "RGB")

        exif_bytes = build_comfyui_exif(img.info)
        icc_profile = img.info.get("icc_profile")
        
        save_kwargs: Dict[str, Any] = {
            "format": "WEBP",
            "lossless": settings["lossless"],
            "quality": settings["quality"],
            "method": settings["method"],
        }
        if exif_bytes:
            save_kwargs["exif"] = exif_bytes
        if icc_profile:
            save_kwargs["icc_profile"] = icc_profile

        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path, **save_kwargs)

    # Preserve original file timestamps (Creation, Modification, Access dates)
    try:
        shutil.copystat(in_path, out_path)
    except Exception:
        pass  # Silently ignore OS-level permission issues with timestamps


def worker_task(in_path: Path, out_path: Path, settings: Dict[str, Any], override: bool) -> Tuple[Path, Path, str, str]:
    """Wrapper for multiprocessing to handle skip logic and safely return results."""
    if out_path.exists() and not override:
        return in_path, out_path, "SKIP", "already exists"
        
    try:
        convert_image(in_path, out_path, settings)
        return in_path, out_path, "OK", ""
    except Exception as e:
        return in_path, out_path, "FAIL", str(e)


def gather_files(input_path: Path, recursive: bool) -> List[Path]:
    """Gathers all PNG files from the input directory."""
    if input_path.is_file():
        return [input_path]
        
    if recursive:
        # rglob("*") + filter is safer for case-insensitivity across OSs
        files = [f for f in input_path.rglob("*") if f.is_file() and f.suffix.lower() == ".png"]
    else:
        files = [f for f in input_path.iterdir() if f.is_file() and f.suffix.lower() == ".png"]
        
    return sorted(files)


def resolve_output_paths(
    files: List[Path], 
    input_path: Path, 
    output_path: Optional[Path], 
    is_batch: bool
) -> List[Path]:
    """Determines the output path for each file, preserving folder structure if needed."""
    out_paths = []
    for in_path in files:
        if output_path and is_batch:
            # Maintain relative folder structure
            rel_path = in_path.relative_to(input_path)
            out_paths.append(output_path / rel_path.with_suffix(".webp"))
        elif output_path:
            out_paths.append(output_path)
        else:
            out_paths.append(in_path.with_suffix(".webp"))
    return out_paths


def parse_args() -> argparse.Namespace:
    """Parses command line arguments."""
    parser = argparse.ArgumentParser(
        description="Convert ComfyUI PNGs to WebP while keeping embedded workflows and dates."
    )
    parser.add_argument("input", type=Path, help="Input PNG file or directory.")
    parser.add_argument("-o", "--output", type=Path, default=None, 
                        help="Output file or directory (default: same as input, .webp extension).")
    parser.add_argument("--no-recursive", action="store_true", 
                        help="Disable recursive scanning (only scan top-level directory).")
    parser.add_argument("--lossless", action="store_true", help="Use lossless compression.")
    parser.add_argument("-q", "--quality", type=int, default=80, 
                        help="Quality for lossy compression 0-100 (default: 80).")
    parser.add_argument("-m", "--method", type=int, default=4, choices=range(0, 7), 
                        help="Compression effort 0-6 (0=fastest, 6=best, default: 4).")
    parser.add_argument("-f", "--override", action="store_true", 
                        help="Overwrite existing WebP files (default: skip existing).")
    parser.add_argument("--delete", action="store_true", 
                        help="Delete original PNG after successful conversion.")
    parser.add_argument("-j", "--jobs", type=int, default=8,
                        help="Number of parallel workers (default: 8).")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    # Resolve paths early to prevent relative_to() errors with mixed absolute/relative paths
    input_path = args.input.resolve()
    if not input_path.exists():
        print(f"Error: Input path '{input_path}' does not exist.")
        sys.exit(1)

    output_path = args.output.resolve() if args.output else None
    is_recursive = not args.no_recursive
    is_batch = input_path.is_dir()

    # 1. Gather files
    files = gather_files(input_path, is_recursive)
    if not files:
        print(f"No PNG files found in '{input_path}'.")
        sys.exit(0)

    # 2. Resolve outputs
    out_paths = resolve_output_paths(files, input_path, output_path, is_batch)

    # 3. Setup execution parameters
    settings = {
        "lossless": args.lossless,
        "quality": args.quality,
        "method": args.method
    }
    workers = min(args.jobs, os.cpu_count() or 1)
    total_files = len(files)
    pad = len(str(total_files))

    print(f"Found {total_files} file(s) to evaluate.")
    print(f"Settings: Lossless={args.lossless} | Quality={args.quality} | Method={args.method}")
    print(f"Workers: {workers} | Recursive={is_recursive} | Override={args.override} | Delete={args.delete}")
    print("-" * 60)

    # 4. Execute multiprocessing pool
    success_count = 0
    skipped_count = 0
    failed_count = 0
    
    try:
        with ProcessPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(worker_task, in_p, out_p, settings, args.override): (in_p, out_p) 
                for in_p, out_p in zip(files, out_paths)
            }
            
            for done_count, future in enumerate(as_completed(futures), start=1):
                in_path, out_path, status, msg = future.result()
                progress = f"[{done_count:>{pad}}/{total_files}]"
                
                if status == "SKIP":
                    print(f"{progress} [SKIP] {out_path.name} ({msg})")
                    skipped_count += 1
                elif status == "OK":
                    print(f"{progress} [OK]   {in_path.name} -> {out_path.name}")
                    success_count += 1
                    if args.delete:
                        try:
                            in_path.unlink()
                        except Exception as e:
                            print(f"         Warning: Could not delete {in_path.name}: {e}")
                else:
                    print(f"{progress} [FAIL] {in_path.name}: {msg}")
                    failed_count += 1

    except KeyboardInterrupt:
        print("\n\nInterrupted by user. Shutting down workers...")
        sys.exit(1)

    # 5. Summary
    print("-" * 60)
    print(f"Complete! Processed: {success_count} | Skipped: {skipped_count} | Failed: {failed_count} | Total: {total_files}")


if __name__ == "__main__":
    main()