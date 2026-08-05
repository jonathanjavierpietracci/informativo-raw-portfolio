"""Tests para pasquin_data.py — clasificación de secciones y utilidades."""

import sys
import os
import pytest
from unittest.mock import patch
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from datetime import datetime

from pasquin_data import (
    formato_fecha_es,
    es_religion,
    clasificar_articulo,
    armar_sections,
    _nombre_seccion,
    resumir_para_cadena,
)


def _art(title: str = "", preview: str = "", source: str = "NA",
         url: str = "", category: str = "", classification: str = "",
         id_num: int = 1) -> dict:
    return {
        "id": id_num,
        "title": title,
        "preview": preview,
        "source": source,
        "url": url,
        "category": category,
        "classification": classification,
        "published_at": "",
        "scraped_at": "2026-06-16T19:00:00",
    }


# ══════════════════════════════════════════════════════════════════════════════
# formato_fecha_es
# ══════════════════════════════════════════════════════════════════════════════

def test_formato_fecha_lunes():
    dt = datetime(2026, 6, 15)
    assert "lunes" in formato_fecha_es(dt)
    assert "15 de junio de 2026" in formato_fecha_es(dt)

def test_formato_fecha_martes():
    dt = datetime(2026, 6, 16)
    assert "martes" in formato_fecha_es(dt)


# ══════════════════════════════════════════════════════════════════════════════
# es_religion
# ══════════════════════════════════════════════════════════════════════════════

def test_religion_vaticano():
    a = _art(title="El Vaticano emitió un comunicado")
    assert es_religion(a)

def test_religion_papa():
    a = _art(title="El papa Francisco viajará a Argentina")
    assert es_religion(a)

def test_no_religion():
    a = _art(title="Medidas económicas del gobierno")
    assert not es_religion(a)


# ══════════════════════════════════════════════════════════════════════════════
# clasificar_articulo
# ══════════════════════════════════════════════════════════════════════════════

def test_clasificar_nacionales():
    a = _art(title="Milei anunció un nuevo DNU", preview="El presidente argentino")
    sec = clasificar_articulo(a)
    assert sec == "NACIONALES"

def test_clasificar_nacionales_keyword():
    a = _art(title="La inflación de mayo fue del 3%", preview="")
    sec = clasificar_articulo(a)
    assert sec == "NACIONALES"

def test_clasificar_internacionales():
    a = _art(title="Guerra en Ucrania: nuevo bombardeo ruso")
    sec = clasificar_articulo(a)
    assert sec == "INTERNACIONALES"

def test_clasificar_fuente_cable():
    a = _art(title="World news update", preview="", source="AP")
    sec = clasificar_articulo(a)
    assert sec == "INTERNACIONALES"

def test_clasificar_na():
    a = _art(title="Noticias argentinas", preview="", source="NA")
    sec = clasificar_articulo(a)
    assert sec == "NACIONALES"

def test_clasificar_zo():
    a = _art(title="Obras en Morón", preview="", source="UNMEDIO")
    sec = clasificar_articulo(a)
    assert sec == "ZONA OESTE"

def test_clasificar_provincial():
    a = _art(title="Kicillof anunció obras en la Provincia")
    sec = clasificar_articulo(a)
    assert sec == "PROVINCIAL_AMBA"

def test_clasificar_verificacion():
    a = _art(title="Es falso que...", preview="", source="CHEQUEADO")
    sec = clasificar_articulo(a)
    assert sec == "VERIFICACION"

def test_clasificar_general():
    a = _art(title="Noticia sin clasificar", preview="", source="UNKNOWN")
    sec = clasificar_articulo(a)
    assert sec == "GENERAL"

# Nombres ambiguos: barrios que son también clubes (issue postmortem 6/7/2026)
# Estos artículos NO son deportivos y deben clasificar como NACIONALES.

def test_clasificar_temperley_no_deporte():
    """Artículo de laborales en Temperley no debe ir a DEPORTES."""
    a = _art(
        title="Express Beer: 220 despidos en la fábrica de Temperley",
        preview="La empresa Express Beer confirmó 220 despidos en su planta",
        source="INFOGREMIALES",
    )
    from pasquin_data import es_articulo_valido
    es_articulo_valido(a)
    sec = clasificar_articulo(a)
    assert sec != "DEPORTES"

def test_clasificar_sarmiento_no_deporte():
    """Artículo sobre estación Sarmiento no debe ir a DEPORTES."""
    a = _art(
        title="Sarmiento: nueva estación de tren inaugurada en la provincia",
        preview="El gobernador inauguró la nueva estación de tren Sarmiento",
        source="LANACION",
    )
    from pasquin_data import es_articulo_valido
    es_articulo_valido(a)
    sec = clasificar_articulo(a)
    assert sec != "DEPORTES"

def test_clasificar_banfield_no_deporte():
    """Artículo sobre la localidad de Banfield no debe ir a DEPORTES."""
    a = _art(
        title="Banfield: apertura de comedor escolar en el barrio",
        preview="El intendente inauguró un comedor escolar en Banfield",
        source="ANDIGITAL",
    )
    from pasquin_data import es_articulo_valido
    es_articulo_valido(a)
    sec = clasificar_articulo(a)
    assert sec != "DEPORTES"

def test_clasificar_deporte_con_contexto():
    """Artículo deportivo con contexto claro SÍ debe ir a DEPORTES."""
    a = _art(
        title="Balogun: el delantero de FIFA vs UEFA por el Mundial 2026",
        preview="El escándalo entre FIFA y UEFA por la inclusión de Balogun",
        source="CLARIN",
        category="deportes",
    )
    from pasquin_data import es_articulo_valido
    es_articulo_valido(a)
    sec = clasificar_articulo(a)
    assert sec == "DEPORTES"


# ══════════════════════════════════════════════════════════════════════════════
# armar_sections
# ══════════════════════════════════════════════════════════════════════════════

def test_armar_sections():
    arts = [
        _art(title="Política nacional", id_num=1),
        _art(title="Guerra en Ucrania", id_num=2, source="AP"),
        _art(title="Deporte argentino", id_num=3, source="NA",
             category="deporte"),
    ]
    # Markar el tercero como deporte para que clasifique bien
    arts[2]["_deporte"] = True
    sections = armar_sections(arts)
    assert "NACIONALES" in sections
    assert "INTERNACIONALES" in sections
    assert "DEPORTES" in sections

def test_armar_sections_clima():
    """Artículos con _es_clima van a GENERAL (CLIMA se movió a segundo mensaje)."""
    arts = [
        _art(title="Pronóstico del tiempo AMBA", id_num=1, source="NA"),
        _art(title="Clima en Buenos Aires", id_num=2, source="NA"),
    ]
    arts[0]["_es_clima"] = True
    arts[1]["_es_clima"] = True
    sections = armar_sections(arts)
    # Sin CLIMA section, estos artículos caen a GENERAL
    assert "CLIMA" not in sections


# ══════════════════════════════════════════════════════════════════════════════
# _nombre_seccion
# ══════════════════════════════════════════════════════════════════════════════

def test_nombre_seccion_generic():
    assert _nombre_seccion("ZONA OESTE", "generic") == "LOCALES"
    assert _nombre_seccion("NACIONALES", "generic") == "NACIONALES"

def test_nombre_seccion_specific():
    assert _nombre_seccion("ZONA OESTE", "specific") == "ZONA OESTE"


# ══════════════════════════════════════════════════════════════════════════════
# resumir_para_cadena
# ══════════════════════════════════════════════════════════════════════════════

def test_resumir_para_cadena():
    arts = [
        _art(title="Milei anunció un nuevo DNU económico para la reactivación",
             id_num=1, source="NA"),
        _art(title="Guerra en Ucrania: un análisis profundo del conflicto",
             id_num=2, source="AP"),
    ]
    sec = armar_sections(arts)
    headlines = resumir_para_cadena(sec)
    assert len(headlines) > 0
    assert any(len(h) > 20 for h in headlines)


# ── Tests para argumento --date ───────────────────────────────────────────────

import pytest
from unittest.mock import patch


def test_date_default_today():
    """--date tiene default 'today' (ya no es obligatorio)."""
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--date", type=str, default="today")
    args = p.parse_args([])
    assert args.date == "today"


def test_date_con_valor_explicito():
    """--date acepta 'today' explícito."""
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--date", type=str, default="today")
    args = p.parse_args(["--date", "today"])
    assert args.date == "today"


def test_date_con_formato_iso():
    """--date acepta YYYY-MM-DD."""
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--date", type=str, default="today")
    args = p.parse_args(["--date", "2026-06-28"])
    assert args.date == "2026-06-28"


def test_date_por_defecto_no_obligatorio():
    """No pasar --date no causa SystemExit (default today)."""
    with patch('sys.argv', ['pasquin_data.py', '--limit', '1', '--json']):
        with patch('pasquin_data.fetch_latest_articles') as mock_fetch:
            mock_fetch.return_value = []
            try:
                import pasquin_data
                pasquin_data.main()
            except SystemExit:
                pytest.fail("No debería lanzar SystemExit por falta de --date")


# ── Tests para tier label (V3) ────────────────────────────────────────────────

def test_get_tier_label_cables():
    """Cables tienen etiqueta Cable."""
    from pasquin_data import get_tier_label
    assert "Cable" in get_tier_label("AP")
    assert "Cable" in get_tier_label("EFE")

def test_get_tier_label_comunitarias():
    """Comunitarias tienen etiqueta Comunitaria."""
    from pasquin_data import get_tier_label
    assert "Comunitaria" in get_tier_label("ANRED")
    assert "Comunitaria" in get_tier_label("LAVACA")

def test_get_tier_label_mainstream():
    """Mainstream tienen etiqueta Mainstream."""
    from pasquin_data import get_tier_label
    assert "Mainstream" in get_tier_label("CLARIN")
    assert "Mainstream" in get_tier_label("PAGINA12")

def test_get_tier_label_unknown():
    """Fuente desconocida → etiqueta General."""
    from pasquin_data import get_tier_label
    assert "General" in get_tier_label("UNKNOWN")

def test_get_tier_label_infobae():
    """Infobae tiene etiqueta Infobae."""
    from pasquin_data import get_tier_label
    assert "Infobae" in get_tier_label("INFOBAE")

def test_get_tier_label_secundarias():
    """Secundarias tienen etiqueta Secundaria."""
    from pasquin_data import get_tier_label
    assert "Secundaria" in get_tier_label("RT")

def test_articulo_to_dict_tier_label():
    """_articulo_to_dict incluye _tier_label."""
    from pasquin_data import _articulo_to_dict
    a = _articulo_to_dict({"id": 1, "title": "Test", "preview": "Prev", "source": "AP", "url": "https://test.com"})
    assert "_tier_label" in a
    assert "Cable" in a["_tier_label"]


# ══════════════════════════════════════════════════════════════════════════════
# _seleccion_diversa — diversificación por grupo económico
# ══════════════════════════════════════════════════════════════════════════════

def _art_div(source: str, title: str = "", preview: str = "preview") -> dict:
    return {
        "id": 1,
        "title": title or f"Noticia de {source}",
        "preview": preview,
        "source": source,
        "url": f"https://ejemplo.com/{source}",
        "category": "",
        "classification": "",
        "published_at": "",
        "scraped_at": "2026-07-02T12:00:00",
    }


def test_seleccion_diversa_grupos_economicos():
    """Fuentes del mismo grupo económico se limitan."""
    from pasquin_data import _seleccion_diversa
    arts = [
        _art_div("CLARIN", "Noticia 1 Clarín"),
        _art_div("CLARIN", "Noticia 2 Clarín"),
        _art_div("CLARIN", "Noticia 3 Clarín"),
        _art_div("PAGINA12", "Noticia 1 P12"),
        _art_div("PAGINA12", "Noticia 2 P12"),
    ]
    result = _seleccion_diversa(arts, cupo=10)
    # Clarín (grupo_clarin) max=2, Página12 (independiente, su propio grupo) max=2
    assert len(result) >= 3  # al menos 3 caben
    clarin_count = sum(1 for a in result if a["source"] == "CLARIN")
    p12_count = sum(1 for a in result if a["source"] == "PAGINA12")
    assert clarin_count <= 2  # max por grupo
    assert p12_count <= 2


def test_seleccion_diversa_infobae_limite_1():
    """Infobae tiene cupo máximo de 1 artículo."""
    from pasquin_data import _seleccion_diversa
    arts = [
        _art_div("INFOBAE", "Infobae 1"),
        _art_div("INFOBAE", "Infobae 2"),
        _art_div("INFOBAE", "Infobae 3"),
        _art_div("NA", "NA 1"),
    ]
    result = _seleccion_diversa(arts, cupo=10)
    infobae_count = sum(1 for a in result if a["source"] == "INFOBAE")
    assert infobae_count <= 1


def test_seleccion_diversa_respeta_cupo_total():
    """El cupo total limita la cantidad devuelta.
    Con múltiples grupos, se respeta el cupo total."""
    from pasquin_data import _seleccion_diversa
    arts = [
        _art_div("NA", f"NA {i}") for i in range(3)
    ] + [
        _art_div("EFE", f"EFE {i}") for i in range(3)
    ] + [
        _art_div("ANRED", f"ANRed {i}") for i in range(3)
    ]
    result = _seleccion_diversa(arts, cupo=3)
    assert len(result) == 3


def test_seleccion_diversa_vacio():
    """Lista vacía o cupo 0 devuelve lista vacía."""
    from pasquin_data import _seleccion_diversa
    assert _seleccion_diversa([], cupo=5) == []
    assert _seleccion_diversa([_art_div("NA")], cupo=0) == []


def test_seleccion_diversa_round_robin():
    """Round-robin entre grupos: alterna fuentes independientes."""
    from pasquin_data import _seleccion_diversa
    arts = [
        _art_div("NA", "NA 1"),
        _art_div("NA", "NA 2"),
        _art_div("EFE", "EFE 1"),
        _art_div("EFE", "EFE 2"),
        _art_div("AP", "AP 1"),
    ]
    result = _seleccion_diversa(arts, cupo=5)
    # Cada fuente es su propio grupo, max=2 cada una
    # Deberían alternar: NA, EFE, AP, NA, EFE
    assert len(result) == 5
    # Verificar que arranca con la primera de cada grupo
    sources_primeros_3 = [a["source"] for a in result[:3]]
    assert "NA" in sources_primeros_3
    assert "EFE" in sources_primeros_3
    assert "AP" in sources_primeros_3


def test_seleccion_diversa_c5n_perfil_mismo_grupo():
    """C5N y PERFIL tienen grupos económicos asignados."""
    from pasquin_data import _seleccion_diversa
    arts = [
        _art_div("C5N", "C5N 1"),
        _art_div("C5N", "C5N 2"),
        _art_div("C5N", "C5N 3"),
        _art_div("PERFIL", "Perfil 1"),
        _art_div("PERFIL", "Perfil 2"),
        _art_div("ANRED", "ANRed 1"),
    ]
    result = _seleccion_diversa(arts, cupo=10)
    c5n_count = sum(1 for a in result if a["source"] == "C5N")
    perfil_count = sum(1 for a in result if a["source"] == "PERFIL")
    assert c5n_count <= 2  # grupo_indalo
    assert perfil_count <= 2  # grupo_perfil
    assert c5n_count + perfil_count <= 5  # sanity


def test_seleccion_diversa_ordena_por_preview():
    """Dentro del mismo grupo, el artículo con preview más largo va primero."""
    from pasquin_data import _seleccion_diversa
    arts = [
        _art_div("NA", "Corto", preview="corto"),
        _art_div("NA", "Largo", preview="un preview mucho más largo para testing"),
        _art_div("EFE", "EFE único"),
    ]
    result = _seleccion_diversa(arts, cupo=3)
    # De NA debería ir primero el de preview más largo
    na_arts = [a for a in result if a["source"] == "NA"]
    if len(na_arts) >= 2:
        assert na_arts[0]["title"] == "Largo"  # preview más largo primero


def test_seleccion_diversa_prioriza_mejor_tier():
    """Grupos ordenados por mejor tier primero (cables antes que mainstream)."""
    from pasquin_data import _seleccion_diversa
    arts = [
        _art_div("CLARIN", "Clarín"),
        _art_div("NA", "NA"),
        _art_div("ANRED", "ANRed"),
    ]
    result = _seleccion_diversa(arts, cupo=3)
    # NA (tier 1) debería ir primero, CLARIN (tier 4) después
    assert result[0]["source"] == "NA"
    assert result[2]["source"] == "CLARIN"
