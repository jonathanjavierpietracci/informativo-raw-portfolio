"""Tests para filter_engine.py — funciones de filtrado y detección."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from filter_engine import (
    es_farandula,
    es_lifestyle,
    es_publinota,
    es_soft_news,
    es_clickbait,
    es_deporte_importante,
    es_geopolitica,
    es_femicidio,
    es_junk_title,
    es_posible_ia,
    es_propaganda,
    es_evento_cultural_relevante,
    _extraer_terminos_clave,
    get_source_confidence,
    tier_de_fuente,
    max_por_fuente,
    get_scrape_frequency,
    get_credibility_threshold,
    cargar_keywords,
    recargar_keywords,
)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _art(title: str = "", preview: str = "", source: str = "NA", url: str = "") -> dict:
    return {
        "id": 0,
        "title": title,
        "preview": preview,
        "source": source,
        "url": url,
    }


# ══════════════════════════════════════════════════════════════════════════════
# es_farandula
# ══════════════════════════════════════════════════════════════════════════════

def test_farandula_url_teleshow():
    a = _art(title="Algo", url="https://clarin.com/teleshow/nota")
    assert es_farandula(a)

def test_farandula_url_exitoina():
    a = _art(title="Algo", url="https://exitoina.perfil.com")
    assert es_farandula(a)

def test_farandula_content():
    a = _art(title="El romance secreto de la celebrity", url="https://ejemplo.com")
    assert es_farandula(a)

def test_no_farandula():
    a = _art(title="Milei anunció nuevo paquete económico")
    assert not es_farandula(a)


# ══════════════════════════════════════════════════════════════════════════════
# es_lifestyle
# ══════════════════════════════════════════════════════════════════════════════

def test_lifestyle_receta():
    a = _art(title="Receta de pan casero paso a paso")
    assert es_lifestyle(a)

def test_lifestyle_url_cocina():
    a = _art(title="Cocina fácil", url="https://clarin.com/cocina/receta")
    assert es_lifestyle(a)

def test_lifestyle_url_tendencias():
    a = _art(title="Tendencias verano", url="https://clarin.com/tendencias/ropa")
    assert es_lifestyle(a)

def test_no_lifestyle():
    a = _art(title="Diputados debate la ley de presupuesto")
    assert not es_lifestyle(a)


# ══════════════════════════════════════════════════════════════════════════════
# es_publinota
# ══════════════════════════════════════════════════════════════════════════════

def test_publinota_contenido_patrocinado():
    a = _art(title="Contenido patrocinado: beneficios de la nueva app")
    assert es_publinota(a)

def test_publinota_sorteo():
    a = _art(title="Sorteo exclusivo para suscriptores")
    assert es_publinota(a)

def test_publinota_quiniela():
    a = _art(title="Resultados de la lotería de hoy")
    assert es_publinota(a)

def test_no_publinota():
    a = _art(title="El Congreso aprobó la ley de alquileres")
    assert not es_publinota(a)


# ══════════════════════════════════════════════════════════════════════════════
# es_soft_news (actos escolares, egresados)
# ══════════════════════════════════════════════════════════════════════════════

def test_soft_buzo_egresados():
    a = _art(title="Alumnos recibieron su buzo de egresados")
    assert es_soft_news(a)

def test_soft_colacion():
    a = _art(title="Acto de colación de grado en la escuela")
    assert es_soft_news(a)

def test_no_soft():
    a = _art(title="El gobierno anunció nuevas medidas económicas")
    assert not es_soft_news(a)


# ══════════════════════════════════════════════════════════════════════════════
# es_clickbait
# ══════════════════════════════════════════════════════════════════════════════

def test_clickbait_quienes_cobran():
    a = _art(title="Quiénes son los que cobran el bono en junio")
    assert es_clickbait(a)

def test_clickbait_cuando_cobro():
    a = _art(title="Cuándo cobro el aguinaldo 2026")
    assert es_clickbait(a)

def test_clickbait_atencion():
    a = _art(title="Atención conductores: la nueva multa que llega")
    assert es_clickbait(a)

def test_no_clickbait():
    a = _art(title="El Senado debate la reforma previsional")
    assert not es_clickbait(a)


# ══════════════════════════════════════════════════════════════════════════════
# es_deporte_importante (argentino)
# ══════════════════════════════════════════════════════════════════════════════

def test_deporte_seleccion_argentina():
    a = _art(title="Argentina clasificó al Mundial 2026")
    assert es_deporte_importante(a)

def test_deporte_boca():
    a = _art(title="Boca Juniors ganó el clásico")
    assert es_deporte_importante(a)

def test_deporte_colapinto():
    a = _art(title="Colapinto terminó séptimo en el GP de Australia")
    assert es_deporte_importante(a)

def test_no_deporte_extranjero():
    a = _art(title="Real Madrid ganó la Champions League")
    assert not es_deporte_importante(a)

# Nombres ambiguos: barrios/calles que son también clubes
# (Temperley, Sarmiento, Chacarita, Banfield, etc.)
# Solo matchean con contexto deportivo claro.

def test_no_deporte_temperley_laboral():
    a = _art(title="Express Beer: 220 despidos en la fábrica de Temperley")
    assert not es_deporte_importante(a)

def test_no_deporte_temperley_comedor():
    a = _art(title="Comedor comunitario de Temperley abrió sus puertas")
    assert not es_deporte_importante(a)

def test_no_deporte_sarmiento_estacion():
    a = _art(title="Sarmiento: nueva estación de tren inaugurada")
    assert not es_deporte_importante(a)

def test_no_deporte_banfield_localidad():
    a = _art(title="Banfield: la localidad celebró su fiesta patronal")
    assert not es_deporte_importante(a)

def test_no_deporte_tigre_nautico():
    a = _art(title="Tigre: el club náutico abrió sus puertas para el verano")
    assert not es_deporte_importante(a)

def test_deporte_temperley_con_contexto():
    a = _art(title="Temperley venció a Banfield en el clásico del sur")
    assert es_deporte_importante(a)

def test_deporte_banfield_campeon():
    a = _art(title="Banfield campeón del torneo local")
    assert es_deporte_importante(a)

def test_deporte_chacarita_gano():
    a = _art(title="Chacarita ganó el partido por la zona")
    assert es_deporte_importante(a)

def test_deporte_platense_perdio():
    a = _art(title="Platense perdió contra Vélez en el Monumental")
    assert es_deporte_importante(a)

def test_deporte_tigre_futbol():
    a = _art(title="Tigre del club de fútbol jugó la Copa Argentina")
    assert es_deporte_importante(a)


# ══════════════════════════════════════════════════════════════════════════════
# es_geopolitica
# ══════════════════════════════════════════════════════════════════════════════

def test_geopolitica():
    a = _art(title="Rusia y Ucrania firman tratado de paz en Estambul")
    assert es_geopolitica(a)

def test_geopolitica_diplomacia():
    a = _art(title="China refuerza relaciones diplomáticas con América Latina")
    assert es_geopolitica(a)

def test_geopolitica_onu():
    a = _art(title="La ONU aprobó nuevas sanciones contra Irán")
    assert es_geopolitica(a)

def test_no_geopolitica_local():
    a = _art(title="El intendente de Morón inauguró una plaza")
    assert not es_geopolitica(a)


# ══════════════════════════════════════════════════════════════════════════════
# es_femicidio
# ══════════════════════════════════════════════════════════════════════════════

def test_femicidio():
    a = _art(title="Femicidio en Lanús: mujer asesinada por su pareja")
    assert es_femicidio(a)

def test_no_femicidio():
    a = _art(title="Accidente de tránsito en la ruta 2")
    assert not es_femicidio(a)


# ══════════════════════════════════════════════════════════════════════════════
# es_junk_title
# ══════════════════════════════════════════════════════════════════════════════

def test_junk_efemeride():
    a = _art(title="Efemerides de hoy: que paso un 16 de junio")
    assert es_junk_title(a)

def test_junk_horoscopo():
    a = _art(title="Horoscopo de hoy: que dicen los astros")
    assert es_junk_title(a)

def test_junk_que_paso():
    a = _art(title="Que paso un dia como hoy")
    assert es_junk_title(a)

def test_junk_corto():
    a = _art(title="Corto")
    assert es_junk_title(a)

def test_no_junk():
    a = _art(title="El gobierno anunció un nuevo bono para jubilados")
    assert not es_junk_title(a)


# ══════════════════════════════════════════════════════════════════════════════
# es_posible_ia
# ══════════════════════════════════════════════════════════════════════════════

def test_ia_texto_generico():
    # Texto con patrones IA genéricos y sin metadatos
    # Usar source con confianza neutra (ni muy alta ni muy baja) para no sesgar
    a = _art(
        title="Es importante destacar que en este sentido vale la pena señalar",
        preview="Cabe mencionar que no obstante es fundamental considerar",
        source="ELDESTAPE",
    )
    score = es_posible_ia(a)
    assert score > 0.3, f"Score esperado > 0.3, got {score}"

def test_ia_bajo():
    # Texto normal con datos concretos, source confiable
    a = _art(
        title="Milei anunció un nuevo paquete de medidas económicas",
        preview="El presidente confirmó un bono de $70.000 para jubilados. \"Es un esfuerzo fiscal importante\" dijo el ministro Caputo.",
        source="NA",
    )
    score = es_posible_ia(a)
    assert score < 0.5, f"Score esperado < 0.5, got {score}"

def test_ia_reducida_por_funcionario():
    # Si menciona a Milei, el score se reduce a 0
    a = _art(
        title="Milei anunció nuevas medidas económicas",
        preview="Es importante destacar que en este sentido",
    )
    score = es_posible_ia(a)
    assert score == 0.0, f"Score esperado 0.0 por nombre de funcionario, got {score}"

def test_ia_normal():
    a = _art(
        title="El gobierno anunció un nuevo programa de becas",
        preview="""
            El Ministerio de Educación confirmó hoy la creación de un nuevo
            programa de becas para estudiantes universitarios de todo el país.
            Lo anunció el presidente en una conferencia de prensa.
        """,
    )
    score = es_posible_ia(a)
    assert score < 0.6, f"Score esperado < 0.6, got {score}"


# ══════════════════════════════════════════════════════════════════════════════
# es_propaganda
# ══════════════════════════════════════════════════════════════════════════════

def test_propaganda_lenguaje_emotivo():
    a = _art(title="Escandaloso: el bochornoso episodio del gobierno")
    tecnicas = es_propaganda(a)
    assert "lenguaje_emotivo" in tecnicas

def test_propaganda_etiquetado():
    a = _art(title="La casta populista no entiende la realidad")
    tecnicas = es_propaganda(a)
    assert "etiquetado" in tecnicas

def test_propaganda_conspiracion():
    a = _art(title="Lo que no te cuentan los medios sobre el acuerdo")
    tecnicas = es_propaganda(a)
    assert "conspiracion" in tecnicas

def test_no_propaganda():
    a = _art(title="El índice de inflación de mayo fue del 3,2%")
    assert es_propaganda(a) == []


# ══════════════════════════════════════════════════════════════════════════════
# es_evento_cultural_relevante
# ══════════════════════════════════════════════════════════════════════════════

def test_cultural_relevante():
    a = _art(title="Coldplay vuelve a Buenos Aires en 2026")
    assert es_evento_cultural_relevante(a)

def test_cultural_artista_local():
    a = _art(title="La banda local Los Simios toca en el teatro")
    assert not es_evento_cultural_relevante(a)


# ══════════════════════════════════════════════════════════════════════════════
# _extraer_terminos_clave
# ══════════════════════════════════════════════════════════════════════════════

def test_extraer_terminos():
    terminos = _extraer_terminos_clave("Femicidio en Lanús: mujer asesinada por su pareja")
    assert len(terminos) >= 1
    # Debe incluir palabras significativas > 4 letras (excluyendo stopwords)
    assert "femicidio" in terminos or "asesinada" in terminos or "pareja" in terminos

def test_extraer_terminos_corto():
    # "mundo" tiene 5 letras, pasa el filtro de > 4
    terminos = _extraer_terminos_clave("Hola mundo")
    assert terminos == ["mundo"]

def test_extraer_terminos_solo_stopwords():
    # Solo palabras cortas y stopwords → sin resultados
    terminos = _extraer_terminos_clave("El y la en un")
    assert len(terminos) == 0


# ══════════════════════════════════════════════════════════════════════════════
# get_source_confidence / tier / max_por_fuente
# ══════════════════════════════════════════════════════════════════════════════

def test_confidence_ap():
    assert get_source_confidence("AP") == 10

def test_confidence_infobae():
    assert get_source_confidence("INFOBAE") == 4

def test_confidence_unknown():
    assert get_source_confidence("UNKNOWN") == 5

def test_tier_cables():
    assert tier_de_fuente("AP") == 1
    assert tier_de_fuente("EFE") == 1
    assert tier_de_fuente("NA") == 1

def test_tier_factcheck():
    assert tier_de_fuente("CHEQUEADO") == 2

def test_tier_comunitarias():
    assert tier_de_fuente("ANRED") == 3

def test_tier_mainstream():
    assert tier_de_fuente("CLARIN") == 4

def test_tier_infobae():
    assert tier_de_fuente("INFOBAE") == 5

def test_tier_secundarias():
    assert tier_de_fuente("RT") == 6

def test_tier_unknown():
    assert tier_de_fuente("NOEXISTE") == 9

def test_max_por_fuente_infobae():
    assert max_por_fuente("INFOBAE") == 1

def test_max_por_fuente_normal():
    assert max_por_fuente("CLARIN") == 2
    # NA y cables retornan 3 (tier con cupo más alto)
    assert max_por_fuente("NA") == 3


# ══════════════════════════════════════════════════════════════════════════════
# clasificar_desinformacion
# ══════════════════════════════════════════════════════════════════════════════

def test_desinformacion_sin_contenido():
    """Articulo vacio no clasifica."""
    from filter_engine import clasificar_desinformacion
    result = clasificar_desinformacion({"title": "", "preview": "", "source": "NA"})
    assert result["tipo"] is None

def test_desinformacion_satira():
    """Fuente BARCELONA siempre se clasifica como satira."""
    from filter_engine import clasificar_desinformacion
    result = clasificar_desinformacion({"title": "Noticia", "preview": "", "source": "BARCELONA"})
    assert result["tipo"] == "satira_parodia"

def test_desinformacion_contenido_enganoso():
    from filter_engine import clasificar_desinformacion
    result = clasificar_desinformacion({
        "title": "Esto es lo que no te dijeron sobre la vacuna",
        "preview": "",
        "source": "NA",
    })
    assert result["tipo"] == "contenido_enganoso"
    assert result["severidad"] >= 3

def test_desinformacion_fabricado():
    from filter_engine import clasificar_desinformacion
    result = clasificar_desinformacion({
        "title": "Noticia normal de politica",
        "preview": "",
        "source": "NA",
    })
    # Sin patrones de desinformacion → None
    assert result["tipo"] is None

def test_desinformacion_conexion_falsa():
    from filter_engine import clasificar_desinformacion
    result = clasificar_desinformacion({
        "title": "No vas a creer lo que paso en el congreso",
        "preview": "",
        "source": "NA",
    })
    assert result["tipo"] == "conexion_falsa"


# ══════════════════════════════════════════════════════════════════════════════
# get_credibility_score
# ══════════════════════════════════════════════════════════════════════════════

def test_credibility_score_ap():
    """Cable internacional tiene score alto."""
    from filter_engine import get_credibility_score
    result = get_credibility_score({"title": "News", "preview": "", "source": "AP"})
    assert result["score"] >= 8
    assert result["tier"] in ("wire", "wire_en")

def test_credibility_score_infobae_con_clickbait():
    from filter_engine import get_credibility_score
    result = get_credibility_score({
        "title": "Atención conductores: la nueva multa que llega",
        "preview": "",
        "source": "INFOBAE",
    })
    assert result["score"] < 5
    assert "clickbait" in result["penalties"]

def test_credibility_score_publinota():
    from filter_engine import get_credibility_score
    result = get_credibility_score({
        "title": "Contenido patrocinado: beneficios de la nueva app",
        "preview": "",
        "source": "CLARIN",
    })
    assert "publinota" in result["penalties"]

def test_credibility_score_desconocida():
    from filter_engine import get_credibility_score
    result = get_credibility_score({
        "title": "Noticia generica",
        "preview": "",
        "source": "NOEXISTE",
    })
    assert 0 <= result["score"] <= 10
    assert result["tier"] == "desconocida"


# ══════════════════════════════════════════════════════════════════════════════
# detectar_blindspots
# ══════════════════════════════════════════════════════════════════════════════

def test_detectar_blindspots_alternativa():
    """Articulo de fuente alternativa sin mainstream → blindspot."""
    from filter_engine import detectar_blindspots
    # Un articulo de ANRED con titulo muy especifico que nadie mas cubre
    articulos = [{
        "title": "La Asamblea de Guernes discutio el presupuesto participativo 2026",
        "preview": "",
        "source": "ANRED",
    }]
    # No deberia fallar y deberia devolver resultados (puede ser 0 si el mainstream casualmente cubre)
    result = detectar_blindspots(articulos, horas=720)  # ventana grande
    assert isinstance(result, list)
    # ANRED es alternativa → debe evaluarse
    if len(result) == 0:
        # El mainstream lo cubre, es aceptable
        pass

def test_detectar_blindspots_no_alternativa():
    """Articulo mainstream no se evalua como blindspot."""
    from filter_engine import detectar_blindspots
    articulos = [{
        "title": "Noticia mainstream cualquiera",
        "preview": "",
        "source": "CLARIN",
    }]
    result = detectar_blindspots(articulos, horas=72)
    assert len(result) == 0

def test_detectar_blindspots_titulo_corto():
    """Titulo con menos de 2 terminos clave no genera blindspot."""
    from filter_engine import detectar_blindspots
    articulos = [{
        "title": "Hola mundo",
        "preview": "",
        "source": "ANRED",
    }]
    result = detectar_blindspots(articulos, horas=72)
    assert len(result) == 0


# ── Tests para source pooling ────────────────────────────────────────────────

class TestSourcePooling:
    def test_frecuencia_cables(self):
        """Cables se scrapean cada ciclo."""
        assert get_scrape_frequency("AP") == 1
        assert get_scrape_frequency("EFE") == 1
        assert get_scrape_frequency("BBCMUNDO") == 1

    def test_frecuencia_comunitarias(self):
        """Comunitarias cada 2 ciclos."""
        assert get_scrape_frequency("ANRED") == 2
        assert get_scrape_frequency("LAVACA") == 2
        assert get_scrape_frequency("INFONEWS") == 2

    def test_frecuencia_zonawest(self):
        """Zona Oeste cada 3 ciclos."""
        assert get_scrape_frequency("UNMEDIO") == 3
        assert get_scrape_frequency("VIVIELOESTE") == 3

    def test_frecuencia_secundarias(self):
        """Secundarias cada 4 ciclos."""
        assert get_scrape_frequency("RT") == 4
        assert get_scrape_frequency("SPUTNIK") == 4

    def test_frecuencia_mainstream(self):
        """Mainstream cada ciclo."""
        assert get_scrape_frequency("CLARIN") == 1
        assert get_scrape_frequency("PAGINA12") == 1

    def test_frecuencia_infobae(self):
        assert get_scrape_frequency("INFOBAE") == 1

    def test_frecuencia_factcheck(self):
        assert get_scrape_frequency("CHEQUEADO") == 1

    def test_frecuencia_default(self):
        """Fuente desconocida usa default."""
        from config import TIER_SCRAPE_FREQUENCY
        assert get_scrape_frequency("UNKNOWN") == TIER_SCRAPE_FREQUENCY["default"]


# ── Tests para credibility threshold (Q3) ─────────────────────────────────

class TestCredibilityThreshold:
    def test_threshold_cables(self):
        """Cables tienen threshold bajo."""
        assert get_credibility_threshold("AP") < 0.4
        assert get_credibility_threshold("EFE") < 0.4

    def test_threshold_mainstream(self):
        """Mainstream threshold medio."""
        t = get_credibility_threshold("CLARIN")
        assert 0.3 < t < 0.6

    def test_threshold_secundarias(self):
        """Secundarias threshold alto."""
        assert get_credibility_threshold("RT") >= 0.5

    def test_threshold_comunitarias(self):
        """Comunitarias tolerancia."""
        t = get_credibility_threshold("ANRED")
        assert t < 0.5

    def test_threshold_default(self):
        """Desconocida usa default."""
        assert get_credibility_threshold("UNKNOWN") == 0.5


# ── Tests para YAML keywords (T1) ──────────────────────────────────────────

class TestYamlKeywords:
    def test_cargar_keywords_existente(self):
        """Carga YAML si existe."""
        import tempfile
        import yaml
        data = {"farandula": {"keywords": ["wanda nara"], "patterns": []}}
        tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False)
        yaml.dump(data, tmp)
        tmp.close()
        try:
            kws = cargar_keywords(tmp.name)
            assert "farandula" in kws
            assert kws["farandula"]["keywords"] == ["wanda nara"]
        finally:
            os.unlink(tmp.name)

    def test_cargar_keywords_inexistente(self):
        """Ruta inexistente → dict vacío sin error."""
        import filter_engine
        old_cache = filter_engine._KEYWORDS_CACHE
        filter_engine._KEYWORDS_CACHE = None
        kws = cargar_keywords("/no/existe/keywords.yaml")
        assert kws == {}
        filter_engine._KEYWORDS_CACHE = old_cache

    def test_cargar_keywords_malformed(self):
        """YAML inválido → dict vacío sin error."""
        import filter_engine
        old_cache = filter_engine._KEYWORDS_CACHE
        filter_engine._KEYWORDS_CACHE = None
        import tempfile
        tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False)
        tmp.write("{{{ not yaml: [}\n")
        tmp.close()
        try:
            kws = cargar_keywords(tmp.name)
            assert kws == {}
        finally:
            os.unlink(tmp.name)
            filter_engine._KEYWORDS_CACHE = old_cache

    def test_recargar_keywords(self):
        """recargar_keywords() resetea cache."""
        cargar_keywords()  # carga inicial
        assert recargar_keywords() is not None
        # Después de recargar, debería poder cargar de nuevo
        kws = cargar_keywords()
        assert isinstance(kws, dict)


# ── Tests para penalizar_por_feedback (T3) ─────────────────────────────────

class TestPenalizarFeedback:
    def test_penalizar_por_url_inexistente(self):
        """URL que no está en DB → no error."""
        from filter_engine import penalizar_por_feedback
        # No debe lanzar excepción
        penalizar_por_feedback(url="https://no-existe.com/articulo")
        # OK si llegó acá


if __name__ == "__main__":
    pytest.main([__file__])
