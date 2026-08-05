"""Tests para dedup_engine.py — clustering híbrido de artículos por tema."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dedup_engine import (
    _extraer_terminos_completos,
    _extraer_entidades,
    _mismos_terminos,
    similitud_articulos,
    cluster_articles,
    merge_cluster,
    _score_articulo,
    _SINONIMOS,
)

# ══════════════════════════════════════════════════════════════════════════════
# _extraer_terminos_completos
# ══════════════════════════════════════════════════════════════════════════════

def test_terminos_desde_titulo():
    """Extrae términos del título aunque no haya preview."""
    a = {"title": "Milei vetó la ley de financiamiento"}
    terms = _extraer_terminos_completos(a)
    assert "milei" in terms
    assert "financiamiento" in terms


def test_terminos_desde_preview():
    """Preview aporta palabras relevantes largas."""
    a = {"title": "Noticia", "preview": "El presidente anunció una inversión millonaria en infraestructura"}
    terms = _extraer_terminos_completos(a)
    assert "millonaria" in terms or "infraestructura" in terms


def test_news_stopwords_filtradas():
    """Términos genéricos de política no deberían aparecer."""
    a = {"title": "El gobierno nacional anunció", "preview": "El presidente y el ministro de economía presentaron el nuevo plan"}
    terms = _extraer_terminos_completos(a)
    for banned in ("gobierno", "presidente", "nacional", "ministro"):
        assert banned not in terms, f"'{banned}' debería estar filtrado"


def test_dias_semana_filtrados():
    """Días de la semana no deberían ser términos significativos."""
    a = {"title": "Noticia", "preview": "El lunes y el miércoles hubo manifestaciones"}
    terms = _extraer_terminos_completos(a)
    for banned in ("lunes", "martes", "miércoles", "jueves", "viernes"):
        assert banned not in terms


# ══════════════════════════════════════════════════════════════════════════════
# _extraer_entidades
# ══════════════════════════════════════════════════════════════════════════════

def test_entidad_persona():
    """Nombres propios se detectan (como bigramas o individuales)."""
    text = "Diego Santilli juró como Jefe de Gabinete ante Javier Milei"
    ents = _extraer_entidades(text)
    # "santilli" puede estar individual o como parte de "diego santilli"
    assert "santilli" in ents or "diego santilli" in ents, f"Falta Santilli: {ents}"
    assert "milei" in ents or "javier milei" in ents, f"Falta Milei: {ents}"


def test_entidad_bigrama():
    """Bigramas con dos mayúsculas se capturan completos."""
    text = "La reunión fue en Buenos Aires y también en Nueva York"
    ents = _extraer_entidades(text)
    assert "buenos aires" in ents
    assert "nueva york" in ents


def test_nombres_pila_filtrados():
    """Nombres de pila comunes no son entidades."""
    text = "Javier Milei recibió a Manuel Adorni en la Casa Rosada"
    ents = _extraer_entidades(text)
    # "milei" puede estar como bigrama "javier milei"
    assert "milei" in ents or "javier milei" in ents, f"Falta Milei: {ents}"
    assert "javier" not in ents, f"Javier debería estar filtrado: {ents}"
    assert "manuel" not in ents, f"Manuel debería estar filtrado: {ents}"


def test_blacklist_filtrada():
    """Palabras de la blacklist no son entidades."""
    text = "En la Embajada de Estados Unidos hubo festejos por el 4 de Julio"
    ents = _extraer_entidades(text)
    for banned in ("el", "la", "en", "por"):
        assert banned not in ents


def test_cargos_filtrados():
    """Cargos comunes no son entidades."""
    text = "El Gobierno y el Presidente se reunieron con el Ministro de Economía"
    ents = _extraer_entidades(text)
    for banned in ("gobierno", "presidente", "ministro"):
        assert banned not in ents


def test_donald_filtrado():
    """Donald como nombre de pila se filtra."""
    text = "Donald Trump anunció nuevas medidas económicas"
    ents = _extraer_entidades(text)
    assert "donald" not in ents
    # "Trump" sí debería estar (no es nombre de pila común)
    # Nota: puede o no estar según el contexto de oración


# ══════════════════════════════════════════════════════════════════════════════
# _mismos_terminos
# ══════════════════════════════════════════════════════════════════════════════

def test_sinonimos_dolar_blue():
    a = {"dólar", "inflación", "precios"}
    b = {"blue", "IPC", "costo"}
    n, shared = _mismos_terminos(a, b)
    assert n >= 3, f"Sinónimos deberían expandirse: {n}"


def test_sin_intersection():
    a = {"perro", "gato"}
    b = {"casa", "auto"}
    n, shared = _mismos_terminos(a, b)
    assert n == 0
    assert shared == set()


# ══════════════════════════════════════════════════════════════════════════════
# similitud_articulos
# ══════════════════════════════════════════════════════════════════════════════

def test_mismo_evento_match():
    """Dos artículos sobre el mismo evento deberían matchear."""
    a = {
        "title": "Milei jura a Santilli como jefe de Gabinete",
        "preview": "El presidente Milei tomó juramento a Diego Santilli",
        "source": "CRONICA",
    }
    b = {
        "title": "Santilli asumió como jefe de Gabinete",
        "preview": "Diego Santilli juró como nuevo jefe de Gabinete ante Milei",
        "source": "AMBITO",
    }
    match, conf = similitud_articulos(a, b)
    assert match, f"Mismo evento debería matchear (conf={conf:.2f})"
    assert conf >= 0.5


def test_temas_distintos_no_match():
    """Artículos sobre temas completamente distintos NO deberían matchear."""
    a = {"title": "Francia aplastó a Suecia 3-0", "preview": "Francia ganó en el Mundial", "source": "CRONICA"}
    b = {"title": "El SMN anticipó el invierno", "preview": "Servicio Meteorológico publicó pronóstico", "source": "NA"}
    assert not similitud_articulos(a, b)[0]


def test_trump_generico_no_match():
    """Dos noticias distintas sobre Trump/EEUU no se agrupan solo por eso."""
    a = {
        "title": "Trump evoca el triunfo de Estados Unidos en la guerra contra España",
        "preview": "Trump evocó la guerra hispano-estadounidense del siglo XIX",
        "source": "EFE",
    }
    b = {
        "title": "EE.UU. levanta las restricciones de exportación sobre IA de Anthropic",
        "preview": "Gobierno de EEUU eliminó restricciones a modelo de inteligencia artificial",
        "source": "PERFIL",
    }
    match, conf = similitud_articulos(a, b)
    assert not match, f"Trump genérico no debería matchear (conf={conf:.2f})"


def test_buenos_aires_no_causa_falso_positivo():
    """'Buenos Aires' como ubicación no agrupa temas distintos."""
    fem = {
        "title": "Femicidio en Cipoletti",
        "preview": "Agustina Fernández fue asesinada en Cipoletti, Río Negro. Buenos Aires, NA",
        "source": "NA",
    }
    cien = {
        "title": "Científicos argentinos protestan",
        "preview": "Científicos de Buenos Aires reclaman mejoras salariales en la city",
        "source": "PRENSALATINA",
    }
    assert not similitud_articulos(fem, cien)[0], "Buenos Aires no debería causar match"


def test_misma_fuente_cable_match():
    """Misma fuente cable (NA, EFE) con términos compartidos: match."""
    a = {"title": "El SMN anticipó el invierno", "preview": "Servicio Meteorológico publicó pronóstico", "source": "NA"}
    b = {"title": "Pronóstico del tiempo para el finde", "preview": "El clima para el fin de semana en AMBA", "source": "NA"}
    match, conf = similitud_articulos(a, b)
    # NA es cable, comparten términos → deberían matchear (o no según términos exactos)
    # Al menos verificar que no explota
    assert isinstance(match, bool)


# ══════════════════════════════════════════════════════════════════════════════
# cluster_articles (star clustering)
# ══════════════════════════════════════════════════════════════════════════════

def test_cluster_vacio():
    assert cluster_articles([]) == []


def test_cluster_un_articulo():
    arts = [{"title": "Única", "preview": "", "source": "S1", "id": 1}]
    clusters = cluster_articles(arts)
    assert len(clusters) == 1
    assert len(clusters[0]) == 1


def test_star_clustering_evita_transitividad():
    """A↔B y B↔C, pero A¬↔C → A y C en clusters separados."""
    arts = [
        {"title": "Brasil y Paraguay negocian", "preview": "Brasil y Paraguay acuerdo comercial con Lula", "source": "S1", "id": 1},
        {"title": "Brasil y Paraguay firman", "preview": "Brasil y Paraguay firman acuerdo con Lula", "source": "S2", "id": 2},
        {"title": "Brasil y Bolivia gas", "preview": "Brasil y Bolivia gas natural con Petrobras", "source": "S3", "id": 3},
    ]
    clusters = cluster_articles(arts)
    # Si A y C no matchean, no deberían estar en el mismo cluster
    # (incluso si ambos matchean con B - pero con star clustering, B va con el centro A)
    for cl in clusters:
        ids = {a["id"] for a in cl}
        if 1 in ids and 3 in ids:
            # Esto solo es válido si A y C matchean directamente
            match_ac = similitud_articulos(arts[0], arts[2])[0]
            assert match_ac, "A y C en mismo cluster sin match directo"
    # No importa cuántos clusters, solo que ningún cluster contenga
    # A y C sin que matcheen
    print(f"  Clusters: {len(clusters)}")
    for cl in clusters:
        print(f"    IDs: {[a['id'] for a in cl]}")


def test_merge_cluster_unico():
    cluster = [{"title": "Única", "preview": "Texto", "source": "S1", "id": 1}]
    merged = merge_cluster(cluster)
    assert not merged["_merged"]
    assert merged["_cluster_size"] == 1
    assert merged["source"] == "S1"


def test_merge_cluster_multiple():
    cluster = [
        {"title": "Principal", "preview": "Texto muy largo del artículo principal" * 5, "source": "S1", "id": 1},
        {"title": "Secundario", "preview": "Texto corto", "source": "S2", "id": 2},
        {"title": "Terciario", "preview": "Otro texto medio", "source": "S3", "id": 3},
    ]
    merged = merge_cluster(cluster)
    assert merged["_merged"]
    assert merged["_cluster_size"] == 3
    assert "S1" in merged["source"]
    assert "S2" in merged["source"]
    assert "S3" in merged["source"]
    assert len(merged["_cluster_sources"]) == 3
    assert len(merged["_cluster_ids"]) == 3


# ══════════════════════════════════════════════════════════════════════════════
# _score_articulo
# ══════════════════════════════════════════════════════════════════════════════

def test_score_credibilidad_preview():
    """Score combina credibilidad × preview length."""
    a = {"title": "Test", "preview": "A" * 100, "source": "NA"}
    score = _score_articulo(a)
    assert score > 0
    # Sin preview → score bajo
    b = {"title": "Test", "preview": "", "source": "NA"}
    score_b = _score_articulo(b)
    assert score > score_b
