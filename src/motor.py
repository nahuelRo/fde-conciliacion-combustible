"""Motor LLM: clasifica un mensaje de carga de combustible y extrae sus datos."""
import logging
import os
import re
import time
from enum import Enum
from typing import Optional

import openai
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError

from prompts import SISTEMA, USUARIO

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("motor")

MODELO = os.getenv("MODELO") or "gemini-3.8-flash"
# Gemini expone una API compatible con el SDK de OpenAI; para otro proveedor solo cambia BASE_URL
BASE_URL = os.getenv("BASE_URL") or "https://generativelanguage.googleapis.com/v1beta/openai/"
# USD por 1M de tokens: precios publicados del modelo (en el plan gratis no se cobra, pero se
# calcula el costo equivalente con el precio de pago para poder compararlo con la meta)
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
def llamar_modelo(client: OpenAI, mensajes: list) -> tuple[str, dict]:
    # max_tokens holgado: los modelos con "thinking" gastan parte en razonar y pueden devolver vacío
    r = client.chat.completions.create(
        model=MODELO, max_tokens=1000, temperature=0,
        messages=[{"role": "system", "content": SISTEMA}] + mensajes,
    )
    uso = {"tokens_entrada": r.usage.prompt_tokens, "tokens_salida": r.usage.completion_tokens}
    return r.choices[0].message.content or "", uso


def _limpiar(texto: str) -> str:
    """Saca las vallas ```json que a veces agrega el modelo."""
    return re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip())


def _campos_fallidos(e: ValidationError) -> list[str]:
    return [".".join(map(str, err["loc"])) or "json" for err in e.errors()]


# 4 y 5. MEDICIÓN + MANEJO DE ERRORES
def motor(entrada: Entrada, client: Optional[OpenAI] = None) -> dict:
    client = client or OpenAI(api_key=os.getenv("LLM_API_KEY"), base_url=BASE_URL)
    mensajes = [{"role": "user", "content": USUARIO.format(**entrada.model_dump())}]
    tokens = {"tokens_entrada": 0, "tokens_salida": 0}
    inicio = time.perf_counter()
    campos: list[str] = []

    for intento in (1, 2):
        try:
            texto, uso = llamar_modelo(client, mensajes)
        except openai.RateLimitError as e:
            return {"error": {"tipo": "limite_de_uso", "detalle": str(e)}}
        except openai.APIConnectionError as e:
            return {"error": {"tipo": "sin_conexion", "detalle": str(e)}}
        except openai.APIStatusError as e:
            return {"error": {"tipo": "api", "codigo": e.status_code, "detalle": e.response.text or e.message}}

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
