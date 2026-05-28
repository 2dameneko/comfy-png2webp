
# ComfyUI PNG to WebP Converter

A fast, multiprocessing Python script to convert ComfyUI PNG images to WebP. 

Standard image converters strip ComfyUI's metadata. This script specifically preserves the embedded workflows, prompts, ICC color profiles, and original file timestamps so you can drag and drop the resulting WebP files directly back into ComfyUI.

## Features

- Preserves ComfyUI `workflow` and `prompt` metadata.
- Retains original file creation and modification timestamps.
- Preserves ICC color profiles.
- Multiprocessing support for fast batch conversions.
- Recursive directory scanning (enabled by default).
- Safe skip/override logic and optional original file deletion.

## Requirements

- Python 3.8 or higher
- Pillow

Install the required dependency:
```bash
pip install Pillow
```

## Usage

**Convert a single file:**
```bash
python comfyui_to_webp.py image.png
```

**Convert a folder (scans subfolders automatically):**
```bash
python comfyui_to_webp.py ./comfyui_outputs/
```

**Convert to a specific output directory:**
```bash
python comfyui_to_webp.py ./comfyui_outputs/ -o ./webp_archive/
```

**Lossless compression with 12 workers:**
```bash
python comfyui_to_webp.py ./comfyui_outputs/ --lossless -j 12
```

**Overwrite existing files and delete original PNGs:**
```bash
python comfyui_to_webp.py ./comfyui_outputs/ -f --delete
```

## Arguments

| Argument | Description |
| :--- | :--- |
| `input` | Input PNG file or directory (Required). |
| `-o, --output` | Output file or directory (Default: same as input). |
| `--no-recursive` | Disable recursive scanning (only scan top-level directory). |
| `--lossless` | Use lossless WebP compression. |
| `-q, --quality` | Quality for lossy compression 0-100 (Default: 80). |
| `-m, --method` | Compression effort 0-6 (0=fastest, 6=best, Default: 4). |
| `-f, --override` | Overwrite existing WebP files (Default: skip existing). |
| `--delete` | Delete original PNG after successful conversion. |
| `-j, --jobs` | Number of parallel workers (Default: 8). |
