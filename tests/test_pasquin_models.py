"""Tests para pasquin_models.py — schemas Pydantic de validación."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pasquin_models import (
    ArticuloPasquin,
    PasquinOutput,
    PicaditoOutput,
    validate_articulo_dict,
    validate_pasquin_dict,
)


# ══════════════════════════════════════════════════════════════════════════════
# ArticuloPasquin — valid
# ══════════════════════════════════════════════════════════════════════════════

def test_articulo_minimo():
    """Articulo con solo campos requeridos."""
    art = ArticuloPasquin(id=1, titulo="Noticia importante", fuente="NA")
    assert art.id == 1
    assert art.titulo == "Noticia importante"
    assert art.fuente == "NA"
    assert art.preview is None

def test_articulo_completo():
    art = ArticuloPasquin(
        id=2,
        titulo="Titulo de ejemplo largo",
        preview="Preview de prueba con mas de 20 caracteres",
        fuente="CLARIN",
        seccion="NACIONALES",
        iptc="medtop:11000000",
        published_at="2026-06-23T10:00:00",
    )
    assert art.seccion == "NACIONALES"
    assert art.iptc == "medtop:11000000"

def test_articulo_titulo_strip():
    """Titulo con espacios se limpia."""
    art = ArticuloPasquin(id=3, titulo="  Hola Mundo  ", fuente="NA")
    assert art.titulo == "Hola Mundo"


# ══════════════════════════════════════════════════════════════════════════════
# ArticuloPasquin — invalid
# ══════════════════════════════════════════════════════════════════════════════

def test_articulo_titulo_demasiado_corto():
    """Titulo menor a 5 caracteres debe fallar."""
    from pydantic import ValidationError
    try:
        ArticuloPasquin(id=4, titulo="Abc", fuente="NA")
        assert False, "Debio lanzar ValidationError"
    except ValidationError:
        pass

def test_articulo_id_negativo():
    from pydantic import ValidationError
    try:
        ArticuloPasquin(id=-1, titulo="Noticia valida", fuente="NA")
        assert False, "Debio lanzar ValidationError"
    except ValidationError:
        pass

def test_articulo_preview_corto_se_convierte_none():
    """Preview < 20 chars → se convierte a None."""
    art = ArticuloPasquin(id=5, titulo="Titulo largo", preview="Corto", fuente="NA")
    assert art.preview is None


# ══════════════════════════════════════════════════════════════════════════════
# PasquinOutput
# ══════════════════════════════════════════════════════════════════════════════

def test_pasquin_output_minimo():
    out = PasquinOutput(
        fecha="2026-06-23",
        edicion=1,
        articulos=[ArticuloPasquin(id=1, titulo="Noticia A", fuente="NA")],
    )
    assert out.fecha == "2026-06-23"
    assert out.edicion == 1
    assert len(out.articulos) == 1

def test_pasquin_output_fecha_invalida():
    from pydantic import ValidationError
    try:
        PasquinOutput(
            fecha="no-es-fecha",
            edicion=1,
            articulos=[ArticuloPasquin(id=1, titulo="Noticia A", fuente="NA")],
        )
        assert False, "Debio lanzar ValidationError por fecha invalida"
    except ValidationError:
        pass

def test_pasquin_output_demasiados_articulos():
    """Max 50 articulos."""
    from pydantic import ValidationError
    arts = [ArticuloPasquin(id=i, titulo=f"Noticia {i}", fuente="NA") for i in range(51)]
    try:
        PasquinOutput(fecha="2026-06-23", edicion=1, articulos=arts)
        assert False, "Debio lanzar ValidationError por mas de 50 articulos"
    except ValidationError:
        pass


# ══════════════════════════════════════════════════════════════════════════════
# PicaditoOutput
# ══════════════════════════════════════════════════════════════════════════════

def test_picadito_output_minimo():
    pic = PicaditoOutput(
        fecha="2026-06-23",
        noticias=[{
            "arranque": "Impactante descubrimiento",
            "lead": "Cientificos en Buenos Aires",
            "narracion": "Una investigacion revelo datos alarmantes sobre el cambio climatico en la region",
            "cierre": "El informe completo se publica la semana que viene",
        }],
    )
    assert pic.fecha == "2026-06-23"
    assert len(pic.noticias) == 1

def test_picadito_output_demasiadas_noticias():
    """Max 10 noticias."""
    from pydantic import ValidationError
    noticias = [{"arranque": "A", "lead": "B", "narracion": "C" * 30, "cierre": "D"} for _ in range(11)]
    try:
        PicaditoOutput(fecha="2026-06-23", noticias=noticias)
        assert False, "Debio lanzar ValidationError por mas de 10 noticias"
    except ValidationError:
        pass


# ══════════════════════════════════════════════════════════════════════════════
# validate_articulo_dict / validate_pasquin_dict
# ══════════════════════════════════════════════════════════════════════════════

def test_validate_articulo_dict_valido():
    ok, errors = validate_articulo_dict({"id": 1, "titulo": "Noticia valida", "fuente": "NA"})
    assert ok
    assert errors == []

def test_validate_articulo_dict_invalido():
    ok, errors = validate_articulo_dict({"id": -1, "titulo": "Abc", "fuente": ""})
    assert not ok
    assert len(errors) > 0

def test_validate_pasquin_dict_valido():
    data = {
        "fecha": "2026-06-23",
        "edicion": 1,
        "articulos": [{"id": 1, "titulo": "Noticia valida", "fuente": "NA"}],
    }
    ok, errors = validate_pasquin_dict(data)
    assert ok
    assert errors == []

def test_validate_pasquin_dict_invalido():
    data = {
        "fecha": "invalida",
        "edicion": 0,
        "articulos": [],
    }
    ok, errors = validate_pasquin_dict(data)
    assert not ok
    assert len(errors) > 0
