# Vaca Muerta Data Pipeline

Data Application sobre Vaca Muerta con dos pipelines: uno diario de precios, que ingiere tres fuentes, y uno mensual de producción no convencional.

La idea es cruzar lo que pasa en los mercados (precio del petróleo, dólar oficial y acciones de las operadoras) con lo que se produce en los pozos. Vaca Muerta es el motor económico de Neuquén, y quería trabajar con datos de la región.

Responde preguntas como:
- ¿Cuánto vale hoy un barril de petróleo en pesos?
- ¿Cuánto vale la producción de cada empresa, mes a mes?
- ¿Cuánto valdría hoy la última producción conocida de Vaca Muerta?

El proyecto está en construcción: por ahora está hecha la extracción del dólar oficial del BCRA.

## Fuentes de datos

| Fuente | Qué trae | Frecuencia | Estado |
|---|---|---|---|
| BCRA, Estadísticas Cambiarias | Dólar oficial | Diaria | ✅ Extracción |
| Twelve Data | Acciones de YPF, Vista y Pampa (NYSE) | Diaria | 🔜 |
| EIA (EE.UU.) | Precio del Brent | Diaria, publicada una vez por semana | 🔜 |
| Secretaría de Energía | Producción no convencional por pozo | Mensual | 🔜 |

## Arquitectura

El pipeline sigue un enfoque ELT: primero cargo el dato crudo en el warehouse y después lo transformo adentro. Lo elegí en vez de ETL porque así el dato original queda guardado. Si cambia una regla de negocio o encuentro un error en una transformación, puedo reprocesar desde lo que ya tengo, sin volver a pedirle meses de datos a las APIs.

```
APIs / CSV → extracción (Python) → bronze → silver → gold
                                   (todo orquestado por Airflow en Docker Compose)
```

- **Bronze:** el dato tal como llegó de la fuente, guardado en Parquet y cargado en tablas raw de Redshift. No tiene lógica de negocio.
- **Silver:** el dato limpio y modelado con dbt: dimensiones (fecha, empresa y pozo, este último con historia de cambios) y hechos de precios y de producción.
- **Gold:** las tablas que responden las preguntas de arriba.

En la extracción solo hago transformaciones de estructura: aplanar el JSON, poner tipos de dato y renombrar columnas. Los cruces entre fuentes y los cálculos van en el warehouse.

## Estructura del repositorio

```
.
├── .github/workflows/ci.yml         # CI: formato, linter y tests en cada PR
├── src/vaca_muerta_data_pipeline/
│   └── extract/
│       └── bcra.py                  # Extracción del dólar oficial (BCRA)
├── tests/
│   └── test_bcra.py                 # Tests de la extracción del BCRA
├── .env.example                     # Variables de entorno a completar
├── pyproject.toml                   # Dependencias y configuración del proyecto
└── uv.lock                          # Versiones exactas de todas las dependencias
```

## Cómo correrlo

Requisitos: [uv](https://docs.astral.sh/uv/) y Git.

1. Clonar el repositorio:

```bash
git clone https://github.com/jeremiasHerr/vaca-muerta-data-pipeline.git
cd vaca-muerta-data-pipeline
```

2. Instalar las dependencias (uv descarga la versión de Python necesaria si no está instalada):

```bash
uv sync
```

3. Configurar las variables de entorno:

```bash
cp .env.example .env
```

4. Correr los tests y el linter:

```bash
uv run pytest
uv run ruff check .
```

5. Probar la extracción del BCRA:

```bash
uv run python -c "from datetime import date; from vaca_muerta_data_pipeline.extract.bcra import extract_usd_rates; print(extract_usd_rates(date(2026, 11, 12), date(2026, 11, 13)))"
```

## Decisiones de diseño

**uv para manejar el entorno.** Genera un lockfile con las versiones exactas de todo

**pandas, sin polars ni Spark.** Los volúmenes son chicos: unas pocas filas por día y un CSV mensual. Spark tiene sentido cuando los datos no entran en una sola máquina, que no es el caso.

**Separar el pedido a la API de la transformación.** Cada fuente tiene una función que pide los datos (`fetch`), otra que convierte el JSON en tabla (`parse`) y otra que une las dos (`extract`).

**A tener en cuenta de la API del BCRA.** Las fechas desde y hasta incluyen los dos extremos. Los días sin cotización no vienen en la respuesta. Cuando no hay datos, la extracción devuelve una tabla vacía con las mismas columnas en vez de un error.

**Fecha del dato y fecha de extracción.** Cada fila tiene la fecha de la cotización y un `extracted_at` con el momento en que la trajo el pipeline, en UTC. Sirve para auditar: si un dato aparece duplicado, puedo ver en qué corridas entró. Uso UTC porque es la referencia que usa Airflow y evita problemas de zonas horarias.

**Dos pipelines en vez de uno.** Los precios se publican todos los días y la producción una vez por mes, así que cada pipeline corre al ritmo de su fuente.

**Ventana desplazada para la EIA.** La EIA publica los precios diarios del Brent una vez por semana, así que el dato de cada día llega con atraso. Cada corrida va a pedir una ventana corrida hacia atrás y cargar con upsert, para completar los días que todavía no estaban publicados sin duplicar los que ya estaban.