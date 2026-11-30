"""Motor LLM: clasifica un mensaje de carga de combustible y extrae sus datos."""
import logging
import os
import re
import time
from enum import Enum
from typing import Optional

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError

from prompts import SISTEMA, USUARIO

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("motor")

MODELO = os.getenv("MODELO", "claude-haiku-5-5")
# USD por 1M de tokens: completar en .env con los precios publicados del modelo
PRECIO_ENTRADA = float(os.getenv("PRECIO_ENTRADA_USD_1M", "0"))
PRECIO_SALIDA = float(os.getenv("PRECIO_SALIDA_USD_1M", "0"))


# 1. CONTRATO DE DATOS
class Clasificacion(str, Enum):
    carga_con_viaje = "carga_con_viaje"
    vuelta_vacia = "vuelta_vacia"
    traslado = "traslado"
    viaje_sin_crear = "viaje_sin_crear"
    anomala = "anomala"
    fuera_de_tema = "fuera_de_tema"


class Entrada(BaseModel):
    mensaje: str = Field(min_length=5, max_length=1000)
    # patente vieja (ABC123) o Mercosur (AB123CD)
    patente: str = Field(pattern=r"^([A-Z]{3}\d{3}|[A-Z]{2}\d{3}[A-Z]{2})$")


class Salida(BaseModel):
    clasificacion: Clasificacion
    # tope técnico contra errores de formato (21000 en vez de 210); la anomalía real
    # (litros vs. capacidad del tanque de cada unidad) la marca la clasificación
    litros: Optional[float] = Field(default=None, ge=0, le=2000)
    monto_ars: Optional[float] = Field(default=None, ge=0)
    estacion: Optional[str] = None
    motivo: str = Field(min_length=10)
    requiere_humano: bool
    confianza: float = Field(ge=0, le=1)


# 3. LLAMADA REAL AL MODELO
def llamar_modelo(client: anthropic.Anthropic, mensajes: list) -> tuple[str, dict]:
    r = client.messages.create(
        model=MODELO, max_tokens=500, system=SISTEMA, messages=mensajes
    )
    uso = {"tokens_entrada": r.usage.input_tokens, "tokens_salida": r.usage.output_tokens}
    return r.content[0].text, uso


def _limpiar(texto: str) -> str:
    """Saca las vallas ```json que a veces agrega el modelo."""
    return re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip())


def _campos_fallidos(e: ValidationError) -> list[str]:
    return [".".join(map(str, err["loc"])) or "json" for err in e.errors()]


# 4 y 5. MEDICIÓN + MANEJO DE ERRORES
def motor(entrada: Entrada, client: Optional[anthropic.Anthropic] = None) -> dict:
    client = client or anthropic.Anthropic()  # lee ANTHROPIC_API_KEY del entorno
    mensajes = [{"role": "user", "content": USUARIO.format(**entrada.model_dump())}]
    tokens = {"tokens_entrada": 0, "tokens_salida": 0}
    inicio = time.perf_counter()
    campos: list[str] = []

    for intento in (1, 2):
        try:
            texto, uso = llamar_modelo(client, mensajes)
        except anthropic.RateLimitError as e:
            return {"error": {"tipo": "limite_de_uso", "detalle": str(e)}}
        except anthropic.APIConnectionError as e:
            return {"error": {"tipo": "sin_conexion", "detalle": str(e)}}
        except anthropic.APIStatusError as e:
            return {"error": {"tipo": "api", "codigo": e.status_code, "detalle": e.message}}

        for k in tokens:
            tokens[k] += uso[k]
        try:
            salida = Salida.model_validate_json(_limpiar(texto))
            break
        except ValidationError as e:
            campos = _campos_fallidos(e)
            log.warning("Intento %s: salida inválida, campos con error: %s", intento, campos)
            mensajes += [
                {"role": "assistant", "content": texto},
                {"role": "user", "content": f"Tu respuesta falló en: {campos}. "
                 "Devolvé SOLO el JSON corregido."},
            ]
    else:
        return {"error": {"tipo": "validacion", "campos": campos, "intentos": 2}}

    latencia_ms = (time.perf_counter() - inicio) * 1000
    costo = (tokens["tokens_entrada"] / 1_000_000 * PRECIO_ENTRADA
             + tokens["tokens_salida"] / 1_000_000 * PRECIO_SALIDA)
    return {"salida": salida.model_dump(mode="json"), "tokens": tokens,
            "costo_usd": round(costo, 6), "latencia_ms": round(latencia_ms, 1),
            "intentos": intento}


if __name__ == "__main__":
    print(motor(Entrada(
        mensaje="Cargué 212 lts en YPF ruta 9, $310000, vuelvo cargado",
        patente="AF123CD")))
