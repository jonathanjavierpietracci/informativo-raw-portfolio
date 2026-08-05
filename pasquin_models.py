"""
Pydantic models for pasquin output validation.

Define schemas estrictos para la salida del pipeline de pasquin,
previniendo campos invalidos, datos faltantes o formatos incorrectos.

Usar en pasquin_data.py y formatear_pasquin.py para validar
la salida antes de entregarla al usuario o publicarla.
"""

from pydantic import BaseModel, Field, field_validator
from typing import Optional, Literal
from datetime import datetime


# ── Categorias controladas ───────────────────────────────────────────

SECCIONES = Literal[
    "NACIONALES",
    "PROVINCIAL_AMBA",
    "INTERNACIONALES",
    "ZONA OESTE",
    "DEPORTES",
    "VERIFICACION",
    "CLIMA",
    "GENERAL",
]

IPTC_CATEGORIES = Literal[
    "medtop:11000000",  # Politica
    "medtop:04000000",  # Economia
    "medtop:02000000",  # Crimen/Justicia
    "medtop:03000000",  # Catastrofes
    "medtop:01000000",  # Arte/Cultura
    "medtop:15000000",  # Deportes
    "medtop:16000000",  # Conflicto
    "medtop:13000000",  # Ciencia/Tecnologia
    "medtop:14000000",  # Sociedad
    "medtop:07000000",  # Salud
    "medtop:06000000",  # Ambiente
    "medtop:05000000",  # Educacion
    "medtop:08000000",  # Interes Humano
    "medtop:09000000",  # Trabajo
    "medtop:10000000",  # Estilo de Vida
    "medtop:12000000",  # Religion
    "medtop:17000000",  # Clima
]


# ── Modelos ──────────────────────────────────────────────────────────

class ArticuloPasquin(BaseModel):
    """Un articulo individual dentro de un pasquin."""
    
    id: int = Field(..., ge=0, description="ID del articulo en la BD")
    titulo: str = Field(..., min_length=5, max_length=200,
                        description="Titulo de la noticia")
    preview: Optional[str] = Field(None, max_length=500,
                                   description="Preview o cuerpo breve")
    fuente: str = Field(..., min_length=2, max_length=20,
                        description="Codigo de la fuente (CLARIN, NA, etc.)")
    seccion: Optional[SECCIONES] = Field(None,
                                         description="Seccion del pasquin")
    iptc: Optional[IPTC_CATEGORIES] = Field(None,
                                            description="Codigo IPTC de la categoria")
    published_at: Optional[str] = Field(None,
                                        description="Fecha de publicacion (ISO)")
    
    @field_validator('titulo')
    @classmethod
    def titulo_no_vacio(cls, v):
        if not v or v.strip() == "":
            raise ValueError("El titulo no puede estar vacio")
        return v.strip()
    
    @field_validator('preview')
    @classmethod
    def preview_si_corta(cls, v):
        """Si preview existe pero es muy corta, reemplazar con None."""
        if v is not None and len(v.strip()) < 20:
            return None
        return v.strip() if v else v


class PasquinOutput(BaseModel):
    """Estructura completa de un pasquin."""
    
    fecha: str = Field(..., description="Fecha del pasquin (YYYY-MM-DD)")
    edicion: int = Field(..., ge=1, description="Numero de edicion")
    titulo: str = Field(default="PASQUIN", max_length=100)
    articulos: list[ArticuloPasquin] = Field(..., min_length=1, max_length=50,
                                             description="Lista de articulos")
    cadena_informativa: Optional[str] = Field(None, max_length=500,
                                              description="Texto de cierre Cadena Informativa")
    fuente_sistema: str = Field(default="noticias-raw")
    
    @field_validator('fecha')
    @classmethod
    def fecha_valida(cls, v):
        try:
            datetime.fromisoformat(v)
        except (ValueError, TypeError):
            raise ValueError(f"Fecha invalida: '{v}'. Usar formato ISO (YYYY-MM-DD)")
        return v


class PicaditoOutput(BaseModel):
    """Estructura de un guion radial picadito."""
    
    fecha: str = Field(..., description="Fecha del picadito")
    locutor: str = Field(default="", max_length=100,
                         description="Nombre del locutor (opcional)")
    apertura: str = Field(default="CORTINA DE APERTURA [musica, 10s]")
    noticias: list[dict] = Field(..., min_length=1, max_length=10,
                                 description="""
        Cada noticia: {
            'arranque': str (frase que capta atencion),
            'lead': str (Que+Quien+Donde+Cuando),
            'narracion': str (Como+Por que, 3-4 oraciones),
            'cierre': str (dato clave movilizador)
        }
        """)
    cierre: str = Field(default="CORTINA DE CIERRE [musica, 10s]")


# ── Funciones de validacion ──────────────────────────────────────────

def validate_articulo_dict(data: dict) -> tuple[bool, list[str]]:
    """Valida un dict de articulo contra el schema. Devuelve (valido, errores)."""
    try:
        ArticuloPasquin(**data)
        return True, []
    except Exception as e:
        return False, [str(e)]


def validate_pasquin_dict(data: dict) -> tuple[bool, list[str]]:
    """Valida un dict de pasquin completo contra el schema."""
    try:
        PasquinOutput(**data)
        return True, []
    except Exception as e:
        return False, [str(e)]
