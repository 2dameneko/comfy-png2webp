#!/usr/bin/env python3
"""
Py2SelfExtract: Converts any Python script into a zlib-compressed, base64-encoded
self-executing one-liner with maximum compression.
"""
import argparse, zlib, base64 as b64, sys
from pathlib import Path

def main():
    p = argparse.ArgumentParser(description="Compress any .py into a self-executing one-liner")
    p.add_argument("input", help="Input script (use '-' for stdin)")
    p.add_argument("-o", "--output", help="Output file (default: stdout)")
    args = p.parse_args()

    data = sys.stdin.buffer.read() if args.input == "-" else Path(args.input).read_bytes()
    if not data:
        print("Error: Empty input.", file=sys.stderr); sys.exit(1)

    # zlib level 9 = maximum compression
    compressed = zlib.compress(data, zlib.Z_BEST_COMPRESSION)
    encoded = b64.b64encode(compressed).decode()

    script = f"#!/usr/bin/env python3\nimport zlib,base64 as b;exec(zlib.decompress(b.b64decode(b'{encoded}')))\n"

    if args.output:
        Path(args.output).write_text(script)
        print(f"✓ Saved to {args.output}")
    else:
        sys.stdout.write(script)

    print(f"  Original: {len(data):,}B → Compressed: {len(compressed):,}B ({len(compressed)/len(data)*100:.1f}%)")

if __name__ == "__main__":
    main()