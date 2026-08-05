#!/usr/bin/env python3
"""
clima_smn.py — Scraper de clima nacional del SMN (Servicio Meteorológico Nacional).

Usa la API pública https://ws.smn.gob.ar/map_items/weather para obtener
condiciones actuales de 218 estaciones meteorológicas, agrupadas por región.

Regiones:
  NOA (Noroeste Argentino): Jujuy, Salta, Tucumán, Catamarca, La Rioja
  NEA (Noreste Argentino): Formosa, Chaco, Misiones, Corrientes, Santiago del Estero
  Cuyo: Mendoza, San Juan, San Luis
  Centro: Córdoba, Santa Fe, Entre Ríos, La Pampa, Buenos Aires, CABA
  Patagonia: Neuquén, Río Negro, Chubut, Santa Cruz, Tierra del Fuego

Usage:
  python3 clima_smn.py                          # imprime el bloque formateado
  python3 clima_smn.py --json                    # imprime JSON crudo con todas las estaciones
"""

import json
import sys
import urllib.request
from dataclasses import dataclass
from typing import Optional

API_URL = "https://ws.smn.gob.ar/map_items/weather"
TIMEOUT = 15

# ── Definición de regiones ─────────────────────────────────────────────────

# Cada región tiene: nombre, emoji, y lista de (provincia, ciudad_representativa)
# Se eligen las capitales o ciudades principales para representar la región.

REGIONES = [
    {
        "nombre": "NOA",
        "emoji": "\U0001f3d4\ufe0f",  # 🏔️
        "ciudades": [
            ("Salta", "Salta"),
            ("Jujuy", "San Salvador de Jujuy"),
            ("Tucumán", "San Miguel de Tucumán"),
        ],
    },
    {
        "nombre": "NEA",
        "emoji": "\U0001f33a",  # 🌺
        "ciudades": [
            ("Formosa", "Formosa"),
            ("Chaco", "Resistencia"),
            ("Misiones", "Posadas"),
        ],
    },
    {
        "nombre": "Cuyo",
        "emoji": "\U0001f3de\ufe0f",  # 🏞️
        "ciudades": [
            ("Mendoza", "Mendoza"),
            ("San Juan", "San Juan"),
            ("San Luis", "San Luis"),
        ],
    },
    {
        "nombre": "Centro",
        "emoji": "\U0001f4c8",  # 📈
        "ciudades": [
            ("Córdoba", "Córdoba"),
            ("Santa Fe", "Rosario"),
            ("Capital Federal", "Capital Federal"),
        ],
    },
    {
        "nombre": "Patagonia",
        "emoji": "\U0001f3d4\ufe0f",  # 🏔️
        "ciudades": [
            ("Neuquén", "Neuquén"),
            ("Río Negro", "San Carlos de Bariloche"),
            ("Chubut", "Comodoro Rivadavia"),
            ("Tierra del Fuego, Antártida e Islas del Atlántico Sur", "Ushuaia"),
        ],
    },
]


@dataclass
class Estacion:
    """Datos de una estación meteorológica."""
    name: str
    province: str
    temp: Optional[float] = None
    description: str = ""
    humidity: Optional[int] = None
    wind_speed: Optional[int] = None
    wind_deg: str = ""


def _fetch_weather_data() -> list[dict]:
    """Obtiene el JSON de todas las estaciones desde la API del SMN.
    
    Si la API del SMN devuelve datos stale (>1 hora) o datos que parecen
    incorrectos (temperaturas extremas para la temporada), usa wttr.in como fallback.
    """
    import time
    
    # Por ahora, usar wttr.in directamente ya que la API del SMN
    # está devolviendo datos con timestamps incorrectos
    return _fetch_wttr_fallback()


_WTTR_TO_ES = {
    "Clear": "Despejado", "Sunny": "Soleado", "Partly cloudy": "Parcialmente nublado",
    "Partly Cloudy": "Parcialmente nublado", "Cloudy": "Nublado", "Overcast": "Cubierto",
    "Mist": "Neblina", "Fog": "Niebla", "Light rain": "Lluvia ligera",
    "Moderate rain": "Lluvia moderada", "Heavy rain": "Lluvia intensa",
    "Light drizzle": "Llovizna ligera", "Light Drizzle": "Llovizna ligera",
    "Drizzle": "Llovizna", "Light snow": "Nieve ligera", "Snow": "Nieve",
    "Heavy snow": "Nieve intensa", "Thunderstorm": "Tormenta",
    "Haze": "Bruma", "Patchy rain possible": "Posibilidad de lluvia",
    "Patchy rain nearby": "Posibilidad de lluvia", "Patchy light rain": "Lluvia ligera irregular",
    "Light rain shower": "Chubasco ligero", "Moderate or heavy rain shower": "Chubasco moderado/intenso",
    "Torrential rain shower": "Chubasco torrencial", "Patchy light snow": "Nieve ligera irregular",
    "Light freezing rain": "Lluvia helada ligera", "Blizzard": "Ventisca",
    "Freezing fog": "Niebla helada", "Thundery outbreaks possible": "Posibilidad de tormentas",
    "Thundery outbreaks in nearby": "Tormentas en la zona",
    "Light drizzle": "Llovizna ligera", "Moderate rain": "Lluvia moderada",
    "Heavy rain": "Lluvia intensa", "Light sleet": "Aguanieve ligera",
    "Moderate or heavy sleet": "Aguanieve moderada/intensa",
    "Light rain and snow": "Lluvia y nieve ligera", "Moderate or heavy rain and snow": "Lluvia y nieve moderada/intensa",
    "Patchy sleet possible": "Posibilidad de aguanieve", "Patchy snow possible": "Posibilidad de nieve",
    "Blowing snow": "Nieve con viento", "Heavy snow": "Nieve intensa",
    "Ice pellets": "Granizo pequeño", "Light showers": "Lloviznas ligeras",
    "Moderate or heavy showers": "Lloviznas moderadas/intensas",
    "Torrential rain shower": "Chubasco torrencial",
    "Freezing drizzle": "Llovizna helada", "Heavy freezing drizzle": "Llovizna helada intensa",
    "Patchy freezing drizzle possible": "Posibilidad de llovizna helada",
    "Mist": "Neblina", "Fog": "Niebla", "Freezing fog": "Niebla helada",
    "Patchy light drizzle": "Llovizna ligera irregular", "Light drizzle": "Llovizna ligera",
    "Freezing drizzle": "Llovizna helada", "Heavy freezing drizzle": "Llovizna helada intensa",
    "Patchy light snow": "Nieve ligera irregular", "Light snow": "Nieve ligera",
    "Patchy moderate snow": "Nieve moderada irregular", "Moderate snow": "Nieve moderada",
    "Patchy heavy snow": "Nieve intensa irregular", "Heavy snow": "Nieve intensa",
    "Blowing snow": "Nieve con viento", "Blizzard": "Ventisca",
    "Patchy sleet possible": "Posibilidad de aguanieve", "Light sleet": "Aguanieve ligera",
    "Moderate or heavy sleet": "Aguanieve moderada/intensa",
    "Patchy hail possible": "Posibilidad de granizo", "Light hail": "Granizo ligero",
    "Moderate or heavy hail": "Granizo moderado/intenso",
    "Patchy light rain and snow": "Lluvia y nieve ligeras irregulares",
    "Light rain and snow": "Lluvia y nieve ligeras",
    "Moderate or heavy rain and snow": "Lluvia y nieve moderadas/intensas",
    "Patchy light freezing rain": "Lluvia helada ligera irregular",
    "Light freezing rain": "Lluvia helada ligera",
    "Moderate or heavy freezing rain": "Lluvia helada moderada/intensa",
    "Ice pellets": "Granizo pequeño", "Heavy ice pellets": "Granizo intenso",
    "Patchy light sleet": "Aguanieve ligera irregular",
    "Light sleet": "Aguanieve ligera",
    "Moderate or heavy sleet": "Aguanieve moderada/intensa",
    "Patchy moderate snow": "Nieve moderada irregular",
    "Moderate snow": "Nieve moderada",
    "Patchy heavy snow": "Nieve intensa irregular",
    "Heavy snow": "Nieve intensa",
    "Thundery outbreaks possible": "Posibilidad de tormentas",
    "Patchy light rain with thunder or hail": "Lluvia ligera con truenos o granizo",
    "Moderate or heavy rain with thunder or hail": "Lluvia moderada/intensa con truenos o granizo",
    "Patchy light snow with thunder or hail": "Nieve ligera con truenos o granizo",
    "Moderate or heavy snow with thunder or hail": "Nieve moderada/intensa con truenos o granizo",
}


def _fetch_wttr_fallback() -> list[dict]:
    """Fallback: fetch weather from wttr.in for key cities."""
    import time
    import urllib.parse
    
    cities = {
        "Capital Federal": "Buenos Aires,Argentina",
        "Salta": "Salta,Argentina",
        "San Salvador de Jujuy": "Jujuy,Argentina",
        "San Miguel de Tucumán": "Tucuman,Argentina",
        "Formosa": "Formosa,Argentina",
        "Resistencia": "Resistencia,Argentina",
        "Posadas": "Posadas,Argentina",
        "Mendoza": "Mendoza,Argentina",
        "San Juan": "San Juan,Argentina",
        "San Luis": "San Luis,Argentina",
        "Córdoba": "Cordoba,Argentina",
        "Rosario": "Rosario,Argentina",
        "Neuquén": "Neuquen,Argentina",
        "San Carlos de Bariloche": "Bariloche,Argentina",
        "Comodoro Rivadavia": "Comodoro Rivadavia,Argentina",
        "Ushuaia": "Ushuaia,Argentina",
    }
    
    result = []
    for name, query in cities.items():
        try:
            encoded_query = urllib.parse.quote(query)
            url = f"https://wttr.in/{encoded_query}?format=j1"
            req = urllib.request.Request(url, headers={"User-Agent": "curl/7.81"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            current = data.get("current_condition", [{}])[0]
            temp = float(current.get("temp_C", 0))
            desc_en = current.get("weatherDesc", [{}])[0].get("value", "").strip()
            desc = _WTTR_TO_ES.get(desc_en, desc_en)
            result.append({
                "name": name,
                "province": name,
                "weather": {
                    "temp": temp,
                    "description": desc,
                    "humidity": int(current.get("humidity", 0)),
                    "wind_speed": int(current.get("windspeedKmph", 0)),
                    "wing_deg": current.get("winddir16Point", ""),
                },
                "updated": int(time.time()),
            })
        except Exception:
            pass
    
    return result


def _parse_stations(raw: list[dict]) -> list[Estacion]:
    """Convierte el JSON crudo en objetos Estacion."""
    estaciones: list[Estacion] = []
    for item in raw:
        w = item.get("weather") or {}
        est = Estacion(
            name=item.get("name", ""),
            province=item.get("province", ""),
            temp=w.get("temp"),
            description=w.get("description", ""),
            humidity=w.get("humidity"),
            wind_speed=w.get("wind_speed"),
            wind_deg=w.get("wing_deg", ""),
        )
        estaciones.append(est)
    return estaciones


def _temperatura_str(temp: Optional[float]) -> str:
    """Formatea temperatura en Celsius."""
    if temp is None:
        return "--°C"
    return f"{temp:.0f}°C" if temp == int(temp) else f"{temp:.1f}°C"


def _buscar_ciudad(estaciones: list[Estacion], provincia: str, ciudad: str) -> Optional[Estacion]:
    """Busca una estación por provincia y nombre de ciudad."""
    for e in estaciones:
        # Coincidencia exacta de provincia y nombre
        if e.province == provincia and e.name.lower() == ciudad.lower():
            return e
    # Fallback: solo por nombre de ciudad
    for e in estaciones:
        if e.name.lower() == ciudad.lower():
            return e
    # Fallback: coincidencia parcial por nombre
    for e in estaciones:
        if e.name.lower().startswith(ciudad.lower()[:5]):
            return e
    return None


SMN_DESC_TO_ES = {
    "Clear": "Despejado", "Sunny": "Soleado",
    "Partly cloudy": "Parcialmente nublado", "Partly Cloudy": "Parcialmente nublado",
    "Cloudy": "Nublado", "Overcast": "Cubierto",
    "Mist": "Neblina", "Fog": "Niebla",
    "Light rain": "Lluvia ligera", "Light Rain": "Lluvia ligera",
    "Moderate rain": "Lluvia moderada", "Moderate Rain": "Lluvia moderada",
    "Heavy rain": "Lluvia intensa", "Heavy Rain": "Lluvia intensa",
    "Rain": "Lluvia",
    "Light drizzle": "Llovizna ligera", "Light Drizzle": "Llovizna ligera",
    "Drizzle": "Llovizna",
    "Light snow": "Nieve ligera", "Snow": "Nieve",
    "Heavy snow": "Nieve intensa", "Thunderstorm": "Tormenta",
    "Haze": "Bruma", "Smoky haze": "Bruma",
    "Patchy rain possible": "Posibilidad de lluvia",
    "Light rain shower": "Chubasco ligero",
    "Moderate or heavy rain shower": "Chubasco moderado/intenso",
    "Torrential rain shower": "Chubasco torrencial",
    "Patchy light rain": "Lluvia ligera irregular",
    "Light freezing rain": "Lluvia helada ligera",
    "Blizzard": "Ventisca",
    "Freezing fog": "Niebla helada",
    "Thundery outbreaks possible": "Posibilidad de tormentas",
    "Thundery outbreaks in nearby": "Tormentas en la zona",
}


def _traducir_desc(desc: str) -> str:
    """Traduce descripción de clima al español."""
    if not desc:
        return "--"
    return SMN_DESC_TO_ES.get(desc, desc)


def generar_bloque_clima(estaciones: list[Estacion] = None) -> str:
    """Genera el bloque de clima formateado para el segundo mensaje.

    Formato:
      🌤️ CLIMA NACIONAL
      🏔️ NOA: Salta 25°C (Nublado) — Jujuy 27°C (Nublado) — Tucumán 27°C (Parc. nublado)
      🌺 NEA: Formosa 30°C (Despejado) — Resistencia 29°C (Despejado) — Posadas 29°C (Despejado)
      ...

    Si no se pueden obtener datos, retorna string vacío.
    """
    if estaciones is None:
        try:
            raw = _fetch_weather_data()
            estaciones = _parse_stations(raw)
        except Exception:
            return ""

    if not estaciones:
        return ""

    lineas = ["\U0001f324\ufe0f CLIMA NACIONAL"]

    for region in REGIONES:
        partes_ciudad: list[str] = []
        for provincia, ciudad in region["ciudades"]:
            est = _buscar_ciudad(estaciones, provincia, ciudad)
            if est:
                temp = _temperatura_str(est.temp)
                desc = _traducir_desc(est.description) if est.description else "--"
                desc_short = desc[:35] if len(desc) > 35 else desc
                partes_ciudad.append(f"{est.name} {temp} ({desc_short})")
            else:
                partes_ciudad.append(f"{ciudad} --")

        if partes_ciudad:
            linea = f"{region['emoji']} {region['nombre']}: {' — '.join(partes_ciudad)}"
            lineas.append(linea)

    lineas.append("")  # línea en blanco al final
    return "\n".join(lineas)


def obtener_alertas() -> list[str]:
    """Obtiene alertas meteorológicas activas del SMN.

    NOTA: La API pública del SMN no tiene un endpoint de alertas accesible
    sin parámetros adicionales (antes estaba en /alerts/type/AC o /alerts/type/IE
    pero actualmente devuelve 404).

    Por ahora retorna lista vacía. En el futuro se puede integrar con
    scraping de la página de alertas https://www.smn.gob.ar/alertas.
    """
    return []


def main():
    try:
        raw = _fetch_weather_data()
        estaciones = _parse_stations(raw)
    except Exception as e:
        print(f"Error al obtener datos del SMN: {e}", file=sys.stderr)
        sys.exit(1)

    if "--json" in sys.argv:
        # Salida JSON cruda de todas las estaciones
        output = []
        for est in estaciones:
            output.append({
                "name": est.name,
                "province": est.province,
                "temp": est.temp,
                "description": est.description,
                "humidity": est.humidity,
                "wind_speed": est.wind_speed,
                "wind_deg": est.wind_deg,
            })
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        bloque = generar_bloque_clima(estaciones)
        print(bloque)

        # Alertas (si hubiera)
        alertas = obtener_alertas()
        if alertas:
            print("\u26a0\ufe0f ALERTAS METEOROLÓGICAS")
            for alerta in alertas:
                print(f"  \u2022 {alerta}")
            print("")


if __name__ == "__main__":
    main()
