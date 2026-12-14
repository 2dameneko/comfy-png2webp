import sys
from PIL import Image

if len(sys.argv) < 2:
    print("Usage: python inspect_webp.py <working_comfyui_image.webp>")
    sys.exit(1)

filepath = sys.argv[1]

# 1. Check PIL's parsed metadata
img = Image.open(filepath)
print("--- PIL Image Info ---")
print("Format:", img.format)
print("Info keys:", list(img.info.keys()))

if 'exif' in img.info:
    print("\nRaw 'exif' bytes in img.info (first 150 bytes):")
    print(img.info['exif'][:150])

print("\n--- Parsed EXIF Tags ---")
exif = img.getexif()
for tag_id, value in exif.items():
    val_str = str(value)
    print(f"Tag {hex(tag_id)}: {val_str[:150]}...")

# 2. Search raw file bytes for the JSON structure
print("\n--- Raw File Byte Search ---")
with open(filepath, 'rb') as f:
    raw_data = f.read()

for keyword in [b'workflow', b'prompt', b'EXIF', b'XMP']:
    idx = raw_data.find(keyword)
    if idx != -1:
        print(f"Found '{keyword.decode()}' at byte offset {idx}")
        # Print 50 bytes before and 100 bytes after to see the chunk header
        start = max(0, idx - 50)
        end = min(len(raw_data), idx + 100)
        print(f"Context bytes: {raw_data[start:end]}\n")