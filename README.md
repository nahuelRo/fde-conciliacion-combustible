# fde-conciliacion-combustible

Motor LLM que recibe el mensaje de un chofer sobre una carga de combustible y devuelve una
clasificación validada (carga con viaje, vuelta vacía, traslado, viaje sin crear, anómala o
fuera de tema), con tokens, costo en USD y latencia. Caso de la PE1: conciliación de
combustible de una empresa de transporte. Todos los datos de ejemplo son ficticios.

## Cómo correrlo desde un clon limpio

```bash
git clone https://github.com/nahuelRo/fde-conciliacion-combustible.git && cd fde-conciliacion-combustible
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # completar ANTHROPIC_API_KEY y los precios del modelo
python src/motor.py      # una consulta de ejemplo
python src/practica.py   # las 5 consultas con la tabla de medición
```

## Variables de entorno
- `ANTHROPIC_API_KEY`: clave de la API (nunca se sube al repo).
- `MODELO`: modelo a usar (por defecto `claude-haiku-5-5`).
- `PRECIO_ENTRADA_USD_1M` / `PRECIO_SALIDA_USD_1M`: precios publicados, en USD por 1M de tokens.

## Estructura
- `src/motor.py`: contrato Pydantic, llamada al modelo, medición y manejo de errores.
- `src/prompts.py`: prompt de sistema y plantilla del mensaje.
- `src/practica.py`: corre 5 consultas y arma la tabla.
