#!/usr/bin/env python3
"""
pipeline_state.py — Pipeline State Machine

Permite guardar y recuperar el estado de un pipeline para poder
reanudar desde fallos. Cada pipeline escribe su estado al empezar
cada paso, y al iniciar el agente puede checkear si hay un pipeline
a medio hacer.

Uso:
    python3 pipeline_state.py save pasquin 3 "articulos seleccionados: 5"
    python3 pipeline_state.py get           # → {"pipeline": "pasquin", "step": 3, ...}
    python3 pipeline_state.py clear         # → borra estado
    python3 pipeline_state.py list          # → lista pipelines activos

Formato archivo: /tmp/pipeline_state.json
{
    "pipeline": "pasquin",
    "step": 3,
    "last_output": "articulos seleccionados: 5",
    "timestamp": "2026-07-09T10:30:00"
}
"""

import json
import os
import sys
from datetime import datetime

STATE_FILE = "/tmp/pipeline_state.json"


def _read() -> dict | None:
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _write(state: dict):
    state["timestamp"] = datetime.now().isoformat()
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def save(pipeline: str, step: int, last_output: str = ""):
    _write({
        "pipeline": pipeline,
        "step": step,
        "last_output": last_output,
    })
    print(f"✅ Estado guardado: {pipeline} paso {step}")


def get_state():
    state = _read()
    if state:
        print(json.dumps(state, indent=2))
    else:
        print("ℹ️  No hay pipeline activo")
        sys.exit(1)


def clear():
    if os.path.exists(STATE_FILE):
        os.remove(STATE_FILE)
        print("✅ Estado eliminado")
    else:
        print("ℹ️  No había estado para eliminar")


def list_states():
    state = _read()
    if state:
        elapsed = (datetime.now() - datetime.fromisoformat(state["timestamp"])).total_seconds()
        print(f"📋 Pipeline activo: {state['pipeline']}")
        print(f"   Paso: {state['step']}")
        print(f"   Hace: {elapsed:.0f}s")
        print(f"   Output: {state.get('last_output', 'N/A')[:60]}")
    else:
        print("ℹ️  No hay pipelines activos")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: pipeline_state.py {save|get|clear|list} [args...]")
        sys.exit(1)

    command = sys.argv[1]

    if command == "save":
        if len(sys.argv) < 4:
            print("Uso: pipeline_state.py save <pipeline> <step> [last_output]")
            sys.exit(1)
        save(sys.argv[2], int(sys.argv[3]), " ".join(sys.argv[4:]) if len(sys.argv) > 4 else "")
    elif command == "get":
        get_state()
    elif command == "clear":
        clear()
    elif command == "list":
        list_states()
    else:
        print(f"Comando desconocido: {command}")
        sys.exit(1)
