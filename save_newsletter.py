#!/usr/bin/env python3
"""Save newsletter output to archive directory.

Usage:
    cat newsletter.txt | python3 save_newsletter.py --tipo newsletter-bip
    python3 save_newsletter.py --tipo picadito --fecha 2026-06-09 < output.txt
    python3 save_newsletter.py --tipo pasquin --content "$(cat borrador.txt)"

Options:
    --tipo      newsletter-bip | pasquin | picadito
    --fecha     YYYY-MM-DD (default: today)
    --ids       JSON array of referenced article IDs (optional)
    --content   Texto directo (alternativa a stdin)
"""
import sys
import os
import json
import argparse
from datetime import date

ARCHIVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "archivo")


def main():
    parser = argparse.ArgumentParser(description="Save newsletter to archive")
    parser.add_argument("--tipo", required=True,
                        choices=["newsletter-bip", "pasquin", "picadito"])
    parser.add_argument("--fecha", default=date.today().isoformat())
    parser.add_argument("--ids", help="JSON array of article IDs")
    parser.add_argument("--content", type=str, default="",
                        help="Texto directo a guardar (alternativa a stdin)")
    args = parser.parse_args()

    # Validate date format (must be YYYY-MM-DD and represent a valid calendar date)
    import re
    from datetime import datetime
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', args.fecha):
        print(f"Error: la fecha debe tener el formato YYYY-MM-DD. Recibido: {args.fecha}", file=sys.stderr)
        sys.exit(1)
    try:
        datetime.strptime(args.fecha, "%Y-%m-%d")
    except ValueError:
        print(f"Error: la fecha es invalida. Recibido: {args.fecha}", file=sys.stderr)
        sys.exit(1)

    # Leer contenido: --content tiene prioridad, después stdin
    if args.content:
        content = args.content.strip()
    else:
        content = sys.stdin.read().strip()

    if not content:
        print("Error: no content. Usá --content 'texto' o pipeá a stdin.", file=sys.stderr)
        sys.exit(1)

    tipo_dir = os.path.join(ARCHIVE_DIR, args.tipo)
    os.makedirs(tipo_dir, exist_ok=True)

    filename = f"{args.fecha}-{args.tipo}.txt"
    filepath = os.path.join(tipo_dir, filename)

    with open(filepath, "w") as f:
        f.write(content)
        f.write("\n")

    # Save metadata if IDs provided
    if args.ids:
        try:
            articulos_ids = json.loads(args.ids)
            if not isinstance(articulos_ids, list):
                raise ValueError("Debe ser una lista de IDs")
        except (json.JSONDecodeError, ValueError) as e:
            print(f"Error: --ids debe ser un array JSON valido de IDs (ej: '[1, 2, 3]'). Detalle: {e}", file=sys.stderr)
            sys.exit(1)

        meta_path = os.path.join(tipo_dir, f"{args.fecha}-{args.tipo}.meta.json")
        meta = {
            "fecha": args.fecha,
            "tipo": args.tipo,
            "articulos_ids": articulos_ids,
            "archivo": filename
        }
        with open(meta_path, "w") as f:
            json.dump(meta, f, indent=2)

    print(f"Guardado: {filepath}")


if __name__ == "__main__":
    main()
