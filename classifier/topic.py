import re

IPTC_CATEGORIES = [
    {
        "iptc": "medtop:11000000",
        "categoria": "Política / Geopolítica",
        "keywords": [
            "presidente", "gobierno", "ministerio", "diputado", "senador",
            "elecciones", "votación", "legislatura", "congreso", "partido",
            "política", "milei", "kirchner", "macri", "bullrich", "adorni",
            "campaña", "político", "oposición", "oficialismo", "decreto",
            "ley", "proyecto", "constitución", "democracia", "geopolítica",
            "trump", "biden", "ee.uu.", "diplomacia", "embajador",
            "tratado", "sanción", "vicepresidente", "jefe de gobierno",
            "intendente", "gobernador", "municipio",
        ],
    },
    {
        "iptc": "medtop:04000000",
        "categoria": "Economía y Negocios",
        "keywords": [
            "economía", "dólar", "inflación", "presupuesto", "pbi",
            "mercado", "bolsa", "acción", "banco", "finanzas",
            "comercio", "exportación", "importación", "fmi", "moneda",
            "recesión", "crecimiento", "deuda", "impuesto", "tasa",
            "salario", "sueldo", "empresa", "corporación", "negocio",
            "pyme", "industria", "producción", "consumo", "precio",
            "trabajo", "empleo", "desempleo", "jubilación", "ahorro",
        ],
    },
    {
        "iptc": "medtop:14000000",
        "categoria": "Sociedad",
        "keywords": [
            "sociedad", "manifestación", "protesta", "marcha", "derechos",
            "igualdad", "género", "diversidad", "inclusión", "pobreza",
            "desigualdad", "comunidad", "barrio", "vecino", "vecinal",
            "educación", "escuela", "universidad", "estudiante", "docente",
            "salud", "hospital", "médico", "enfermedad", "vacuna",
            "transporte", "colectivo", "tren", "subte", "tránsito",
            "vivienda", "inseguridad", "delincuencia", "robo", "asalto",
        ],
    },
    {
        "iptc": "medtop:13000000",
        "categoria": "Ciencia y Tecnología",
        "keywords": [
            "ciencia", "tecnología", "investigación", "descubrimiento",
            "inteligencia artificial", "ia", "robot", "dron", "software",
            "hardware", "internet", "digital", "app", "aplicación",
            "computación", "datos", "algoritmo", "blockchain", "cripto",
            "bitcoin", "innovación", "startup", "programación", "código",
            "nasa", "spacex", "satélite", "espacio", "cohete",
            "energía", "renovable", "solar", "eólica", "nuclear",
        ],
    },
    {
        "iptc": "medtop:01000000",
        "categoria": "Cultura y Espectáculos",
        "keywords": [
            "cultura", "espectáculo", "música", "cine", "teatro",
            "show", "concierto", "festival", "artista", "actor",
            "actriz", "director", "película", "serie", "netflix",
            "libro", "literatura", "poesía", "novela", "escritor",
            "pintura", "museo", "exposición", "galería", "arte",
            "tv", "televisión", "programa", "conductor", "periodista",
            "premio", "oscar", "martín fierro", "gardel",
        ],
    },
    {
        "iptc": "medtop:15000000",
        "categoria": "Deportes",
        "keywords": [
            "deporte", "fútbol", "boca", "river", "selección", "argentina",
            "mundial", "libertadores", "sudamericana", "liga", "partido",
            "gol", "messi", "maradona", "scaloni", "colapinto",
            "fórmula 1", "automovilismo", "tenis", "básquet", "rugby",
            "vóley", "boxeo", "atletismo", "ciclismo", "natación",
            "campeón", "campeonato", "torneo", "olimpíadas", "juegos",
            "raúl", "club", "deportivo", "estadio", "hincha",
        ],
    },
    {
        "iptc": "medtop:02000000",
        "categoria": "Seguridad y Judiciales",
        "keywords": [
            "seguridad", "policía", "delito", "crimen", "violencia",
            "asesinato", "homicidio", "feminicidio", "robo", "asalto",
            "secuestro", "narcotráfico", "droga", "cárcel", "prisión",
            "juez", "fiscal", "tribunal", "corte", "justicia",
            "juicio", "condena", "sentencia", "abogado", "causa",
            "investigación", "detenido", "procesado", "allanamiento",
            "corrupción", "lavado", "mafia", "banda", "delincuente",
        ],
    },
    {
        "iptc": "medtop:05000000",
        "categoria": "Educación",
        "keywords": [
            "educación", "escuela", "universidad", "colegio", "docente",
            "profesor", "alumno", "estudiante", "aula", "clase",
            "examen", "materia", "carrera", "facultad", "cátedra",
            "beca", "financiamiento", "presupuesto educativo", "paro",
            "libro de texto", "primaria", "secundaria", "jardín",
        ],
    },
    {
        "iptc": "medtop:07000000",
        "categoria": "Salud",
        "keywords": [
            "salud", "hospital", "médico", "enfermedad", "vacuna",
            "pandemia", "epidemia", "tratamiento", "medicamento", "fármaco",
            "paciente", "clínica", "sanidad", "bienestar", "mental",
            "covid", "virus", "bacteria", "cirugía", "terapia",
            "alimentación", "nutrición", "ejercicio", "prevención",
        ],
    },
    {
        "iptc": "medtop:06000000",
        "categoria": "Ambiente",
        "keywords": [
            "ambiente", "ecología", "naturaleza", "clima", "calentamiento",
            "cambio climático", "contaminación", "reciclaje", "sustentable",
            "bosque", "agua", "océano", "especie", "animal", "planta",
            "extinción", "conservación", "energía renovable", "carbono",
            "emisiones", "sequía", "inundación", "tormenta", "temporal",
        ],
    },
    {
        "iptc": "medtop:03000000",
        "categoria": "Catástrofes y Accidentes",
        "keywords": [
            "accidente", "catástrofe", "tragedia", "terremoto", "tsunami",
            "huracán", "inundación", "incendio", "explosión", "derrumbe",
            "choque", "colisión", "descarrilamiento", "naufragio",
            "víctima", "fallecido", "herido", "evacuación", "rescate",
            "bombero", "defensa civil", "emergencia", "desastre",
        ],
    },
    {
        "iptc": "medtop:16000000",
        "categoria": "Conflictos y Guerra",
        "keywords": [
            "guerra", "conflicto", "ejército", "militar", "ataque",
            "bomba", "explosión", "invasión", "ocupación", "tropas",
            "ucrania", "rusia", "gaza", "israel", "hamás", "hezbollah",
            "iran", "ee.uu.", "otan",
            "alto al fuego", "alto el fuego",
            "acuerdo de paz", "proceso de paz", "negociaciones de paz",
            "tratado de paz", "conversaciones de paz", "misión de paz",
            "paz mundial", "paz y seguridad", "paz duradera", "paz justa",
            "refugiado", "desplazado", "sanción", "embargo", "defensa",
        ],
    },
    {
        "iptc": "medtop:08000000",
        "categoria": "Interés Humano",
        "keywords": [
            "historia", "superación", "solidaridad", "voluntario",
            "donación", "familia", "madre", "padre", "hijo",
            "aniversario", "homenaje", "record", "curiosidad",
            "inspiración", "comunidad", "vecino solidario",
        ],
    },
]


def classify_topic(title: str, preview: str) -> dict:
    text = f"{title} {preview}".lower()

    best = {"iptc": "", "categoria": "General", "subcategoria": "", "tags": []}
    best_score = 0

    for cat in IPTC_CATEGORIES:
        score = 0
        found_tags = []
        for kw in cat["keywords"]:
            if re.search(r"\b" + re.escape(kw.lower()) + r"\b", text):
                score += 1
                found_tags.append(kw.lower())

        if score > best_score:
            best_score = score
            best = {
                "iptc": cat["iptc"],
                "categoria": cat["categoria"],
                "subcategoria": "",
                "tags": found_tags[:5],
            }

    if best_score == 0 and any(
        w in text
        for w in ["noticias", "información", "nuevo", "último", "ayer", "hoy"]
    ):
        best = {
            "iptc": "medtop:20001372",
            "categoria": "General",
            "subcategoria": "",
            "tags": [],
        }

    return best


def get_all_categories() -> list[dict]:
    return [
        {"iptc": c["iptc"], "categoria": c["categoria"]}
        for c in IPTC_CATEGORIES
    ]
