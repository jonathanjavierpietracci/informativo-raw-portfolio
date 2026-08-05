"""
Geographic entity validation for noticias-raw.

Verifica que las entidades geograficas extraidas de articulos
existan en el vocabulario controlado de Argentina (provincias,
partidos, localidades).

Previene alucinaciones geograficas: si un articulo menciona
"Morón" (localidad) vs "Morón" (partido), lo resuelve contra
el gazetteer conocido.
"""

import re
from typing import Optional

# ── Vocabulario controlado ───────────────────────────────────────────

# Fuente: skills/geo-noticias-argentina/SKILL.md
PROVINCIAS = {
    "buenos aires": "AR-B",
    "caba": "AR-C",
    "ciudad autonoma de buenos aires": "AR-C",
    "catamarca": "AR-K",
    "chaco": "AR-H",
    "chubut": "AR-U",
    "cordoba": "AR-X",
    "corrientes": "AR-W",
    "entre rios": "AR-E",
    "formosa": "AR-P",
    "jujuy": "AR-Y",
    "la pampa": "AR-L",
    "la rioja": "AR-F",
    "mendoza": "AR-M",
    "misiones": "AR-N",
    "neuquen": "AR-Q",
    "rio negro": "AR-R",
    "salta": "AR-A",
    "san juan": "AR-J",
    "san luis": "AR-D",
    "santa cruz": "AR-Z",
    "santa fe": "AR-S",
    "santiago del estero": "AR-G",
    "tierra del fuego": "AR-V",
    "tucuman": "AR-T",
}

PARTIDOS_GBA = {
    "almirante brown", "avellaneda", "berazategui", "berisso",
    "campana", "cañuelas", "ensenada", "escobar",
    "esteban echeverria", "exaltacion de la cruz", "ezeiza",
    "florencio varela", "general alvarado", "general las heras",
    "general lavalle", "general paz", "general pueyrredon",
    "general rodriguez", "general san martin", "gral. san martin",
    "hurlingham", "ituzaingo", "jose c. paz", "la matanza",
    "la plata", "lanus", "lomas de zamora", "lujan",
    "marcos paz", "merlo", "moreno", "moron",
    "pilar", "pinamar", "presidente peron", "quilmes",
    "san fernando", "san isidro", "san miguel",
    "san vicente", "tigre", "tres de febrero",
    "vicente lopez", "villa gesell", "zarate",
}

LOCALIDADES_ZO = {
    "castelar", "haedo", "villa sarmiento", "el palomar",
    "ituzaingo", "hurlingham", "villa tesei", "william c. morris",
    "merlo", "pontevedra", "san antonio de padua",
    "moreno", "paso del rey", "la reja",
    "caseros", "ciudadela", "el libertador",
    "san justo", "ramos mejia", "lomas del mirador", "gonzalez catan",
    "general rodriguez", "marcos paz",
}

# Lugares ambiguos que requieren contexto para desambiguar
AMBIGUOUS = {
    "san martin": {
        "partidos": ["General San Martin (GBA)", "San Martin (Mendoza)", "San Martin (Corrientes)"],
        "default": "General San Martin, GBA",
    },
    "cordoba": {
        "type": "provincia_y_ciudad",
        "note": "Puede ser provincia o ciudad. Si el texto menciona 'Cordoba capital' o 'ciudad de Cordoba' → localidad. Si no → provincia.",
    },
    "moron": {
        "note": "Puede ser partido o localidad (cabecera). Por defecto → partido.",
    },
}


def normalize_name(name: str) -> str:
    """Normaliza nombre geografico: quita acentos, pasa a minuscula."""
    replacements = {
        'á': 'a', 'é': 'e', 'í': 'i', 'ó': 'o', 'ú': 'u',
        'ñ': 'ñ', 'ü': 'u',
    }
    name = name.lower().strip()
    for a, b in replacements.items():
        name = name.replace(a, b)
    return name


def validate_provincia(provincia: str) -> Optional[str]:
    """Valida que 'provincia' exista en el vocabulario. Devuelve ISO o None."""
    norm = normalize_name(provincia)
    return PROVINCIAS.get(norm)


def validate_partido(partido: str) -> Optional[str]:
    """Valida que 'partido' exista en el vocabulario de PBA. Devuelve nombre normalizado o None."""
    norm = normalize_name(partido)
    if norm in PARTIDOS_GBA:
        return partido.strip().title()  # devuelve con formato
    return None


def validate_localidad(localidad: str) -> Optional[str]:
    """Valida que 'localidad' exista en el vocabulario de Zona Oeste."""
    norm = normalize_name(localidad)
    if norm in LOCALIDADES_ZO:
        return localidad.strip().title()
    return None


def disambiguate(entity: str, context: str = "") -> dict:
    """Desambigua entidades geograficas con multiples significados.
    
    Args:
        entity: La entidad a desambiguar (ej: "San Martin", "Cordoba")
        context: Texto adicional para ayudar a la desambiguacion
    
    Returns:
        Dict con 'resolved' (la entidad desambiguada) y 'confidence' (0-1)
    """
    norm = normalize_name(entity)
    
    if norm == "san martin":
        if "mendoza" in context.lower():
            return {"resolved": "San Martin (Mendoza)", "confidence": 0.9}
        if "corrientes" in context.lower():
            return {"resolved": "San Martin (Corrientes)", "confidence": 0.9}
        return {"resolved": "General San Martin, GBA", "confidence": 0.6}
    
    if norm == "cordoba":
        if any(kw in context.lower() for kw in ["capital", "ciudad de cordoba"]):
            return {"resolved": "Cordoba Capital", "confidence": 0.9}
        return {"resolved": "Cordoba (provincia)", "confidence": 0.7}
    
    if norm == "moron":
        return {"resolved": "Moron (partido)", "confidence": 0.8}
    
    return {"resolved": entity, "confidence": 1.0}


def validate_geo_classification(classification: dict) -> list[str]:
    """Valida una clasificacion geografica contra el vocabulario controlado.
    
    Args:
        classification: Dict con keys 'nivel', 'pais', 'provincia', 'partido', 'localidad'
    
    Returns:
        Lista de errores encontrados (vacia si todo ok)
    """
    errors = []
    nivel = classification.get("nivel", "")
    pais = classification.get("pais", "")
    
    if pais and pais.upper() == "AR":
        provincia = classification.get("provincia", "")
        if provincia:
            if not validate_provincia(provincia):
                errors.append(f"Provincia desconocida: '{provincia}'")
        
        partido = classification.get("partido", "")
        if partido:
            if not validate_partido(partido):
                errors.append(f"Partido desconocido: '{partido}'")
        
        localidad = classification.get("localidad", "")
        if localidad:
            if not validate_localidad(localidad):
                # Podria ser localidad de otra zona, solo warning
                errors.append(f"Localidad no reconocida en ZO: '{localidad}' (puede ser valida fuera de Zona Oeste)")
    
    return errors


def suggest_fix(entity: str) -> Optional[str]:
    """Sugiere correccion para una entidad no reconocida."""
    norm = normalize_name(entity)
    
    # Correcciones comunes
    corrections = {
        "la matansa": "La Matanza",
        "matanza": "La Matanza",
        "san just": "San Justo",
        "ciudad de buenos aires": "CABA",
        "cap fed": "CABA",
        "bs as": "Buenos Aires",
        "bs.as": "Buenos Aires",
        "pcia de buenos aires": "Buenos Aires",
        "provincia de bs as": "Buenos Aires",
        "gba": "Buenos Aires (AMBA)",
        "amba": "Buenos Aires (AMBA)",
    }
    
    return corrections.get(norm)
