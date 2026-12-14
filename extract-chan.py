#!/usr/bin/env python3
"""
Simple script for extracting prompts from image files.
Supports ComfyUI (JSON) and Automatic1111 (text parameters) metadata.
Format is auto-detected based on the metadata structure.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Union
from PIL import Image
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv

# ============================================================================
# Prompt extraction functions
# ============================================================================

def _parse_comfy_json(raw: str) -> str:
    """
    Parses ComfyUI JSON metadata and returns the combined text fields.
    """
    if not raw:
        return ""
    raw_str = str(raw).strip()
    # Strip possible "workflow:" or "prompt:" prefixes
    if raw_str.startswith("workflow:"):
        raw_str = raw_str[9:]
    elif raw_str.startswith("prompt:"):
        raw_str = raw_str[7:]
    try:
        data = json.loads(raw_str)
    except:
        return ""

    if isinstance(data, dict):
        texts = []
        # Iterate over graph nodes
        for node in data.values():
            if isinstance(node, dict):
                inputs = node.get("inputs", {})
                if isinstance(inputs, dict) and "text" in inputs:
                    t = inputs["text"]
                    if isinstance(t, str) and t.strip():
                        texts.append(t.strip())
        if texts:
            return " | ".join(texts)
        # Alternative format (nodes list)
        nodes = data.get("nodes", [])
        if nodes:
            texts = []
            for node in nodes:
                if isinstance(node, dict) and node.get("type") == "CLIPTextEncode":
                    wv = node.get("widgets_values", [])
                    if wv and isinstance(wv[0], str) and wv[0].strip():
                        texts.append(wv[0].strip())
            if texts:
                return " | ".join(texts)
    return ""


def _extract_a1111_prompt(raw: str) -> str:
    """
    Extracts the positive prompt from Automatic1111 text parameters.
    Expects a string like: "prompt\nNegative prompt: ...\nSteps: ..."
    """
    if not raw:
        return ""
    text = str(raw).strip()
    # Find the negative prompt separator
    neg_marker = "Negative prompt:"
    if neg_marker in text:
        text = text.split(neg_marker, 1)[0].strip()
    # Remove possible parameter lines starting with "Steps:" etc.
    lines = text.splitlines()
    prompt_lines = []
    for line in lines:
        if line.strip().startswith(("Steps:", "Sampler:", "CFG scale:", "Seed:", "Size:", "Model hash:", "Model:", "Denoising strength:", "Clip skip:", "ENSD:", "Hires", "VAE")):
            break
        prompt_lines.append(line)
    return "\n".join(prompt_lines).strip()


def extract_prompt_from_image(img_path: Union[str, Path]) -> str:
    """
    Main function: detects the format (ComfyUI or A1111) and returns the prompt.
    """
    try:
        with Image.open(img_path) as img:
            info = img.info
            exif = img.getexif()
            # Collect all metadata sources
            sources = [info]
            if exif:
                # Convert EXIF to a dict (tags 0x010f = Software, 0x9286 = UserComment, etc.)
                exif_dict = {}
                for tag_id, value in exif.items():
                    exif_dict[tag_id] = value
                sources.append(exif_dict)

            for src in sources:
                # Look for known keys
                for key in ("prompt", "workflow", "parameters", "sd-metadata"):
                    if key in src:
                        raw = src[key]
                        # Decode bytes if needed
                        if isinstance(raw, bytes):
                            try:
                                raw = raw.decode("utf-8", errors="ignore")
                            except:
                                continue
                        elif not isinstance(raw, str):
                            raw = str(raw)

                        raw_str = raw.strip()

                        # --- Detect the format ---
                        if key in ("prompt", "workflow", "sd-metadata"):
                            # This might be ComfyUI JSON
                            # Check: after removing the prefix, the string starts with '{'
                            stripped = raw_str
                            if stripped.startswith("workflow:"):
                                stripped = stripped[9:]
                            elif stripped.startswith("prompt:"):
                                stripped = stripped[7:]
                            if stripped.startswith("{") and _parse_comfy_json(raw_str):
                                # This is ComfyUI
                                result = _parse_comfy_json(raw_str)
                                if result:
                                    return result
                            # If no JSON was recognized, treat it as A1111 (plain text)
                            else:
                                result = _extract_a1111_prompt(raw_str)
                                if result:
                                    return result
                        elif key == "parameters":
                            # Explicit A1111 key
                            result = _extract_a1111_prompt(raw_str)
                            if result:
                                return result

                # Additionally check EXIF tags (in JPEG they may be in UserComment)
                if src is exif_dict:
                    # 0x9286 = UserComment, 0x010F = Software, 0x0110 = Model
                    for tag in (0x9286, 0x010F, 0x0110):
                        if tag in exif_dict:
                            raw = exif_dict[tag]
                            if isinstance(raw, bytes):
                                raw = raw.decode("utf-8", errors="ignore")
                            # Try as ComfyUI
                            if raw.lstrip().startswith("{") or raw.lstrip().startswith("workflow:"):
                                result = _parse_comfy_json(raw)
                                if result:
                                    return result
                            # Otherwise try as A1111
                            result = _extract_a1111_prompt(raw)
                            if result:
                                return result
            return ""
    except Exception:
        return ""


# ============================================================================
# Helper functions for file handling
# ============================================================================

def is_image_file(path: Path) -> bool:
    return path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}


def gather_images(input_path: Path, recursive: bool = True) -> list[Path]:
    """Collects a list of image files from a file or directory."""
    if input_path.is_file():
        return [input_path] if is_image_file(input_path) else []
    if input_path.is_dir():
        if recursive:
            return sorted([f for f in input_path.rglob("*") if f.is_file() and is_image_file(f)])
        else:
            return sorted([f for f in input_path.iterdir() if f.is_file() and is_image_file(f)])
    return []


# ============================================================================
# Main logic
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Extract prompts from images (ComfyUI and Automatic1111)."
    )
    parser.add_argument("input", type=Path, help="Path to a file or directory with images.")
    parser.add_argument("-r", "--recursive", action="store_true",
                        help="Recursively traverse subdirectories (enabled by default for directories).")
    parser.add_argument("-o", "--output", type=Path, default=None,
                        help="Save results to a CSV file (prints to console by default).")
    parser.add_argument("--workers", type=int, default=8,
                        help="Number of threads for parallel processing (default 8).")
    args = parser.parse_args()

    input_path = args.input.resolve()
    if not input_path.exists():
        print(f"Error: path '{input_path}' does not exist.", file=sys.stderr)
        sys.exit(1)

    # Determine recursion: for a directory it defaults to True, for a file it doesn't matter
    recursive = args.recursive if input_path.is_dir() else False

    files = gather_images(input_path, recursive)
    if not files:
        print("No images found.")
        sys.exit(0)

    print(f"Found images: {len(files)}")
    print("Extracting prompts...")

    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        future_to_file = {executor.submit(extract_prompt_from_image, f): f for f in files}
        for future in as_completed(future_to_file):
            f = future_to_file[future]
            try:
                prompt = future.result()
            except Exception as e:
                prompt = f"ERROR: {e}"
            results.append((str(f), prompt))

    # Output results
    if args.output:
        output_path = args.output.resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(["file", "prompt"])
            writer.writerows(results)
        print(f"Results saved to {output_path}")
    else:
        for file_path, prompt in results:
            # Truncate the prompt for readability in the console
            display_prompt = prompt if len(prompt) <= 200 else prompt[:200] + "..."
            print(f"\n=== {file_path} ===")
            print(display_prompt if display_prompt else "(no prompt found)")


if __name__ == "__main__":
    main()
