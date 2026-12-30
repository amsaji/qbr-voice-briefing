# qbr-voice-briefing

CLI en Python que transforma datos estructurados de cuentas SaaS (estilo Odoo) en **briefings ejecutivos de voz de 60 a 90 segundos** usando **Cartesia AI TTS**, con validación estricta, generación de guion en texto plano y caché en disco por hash SHA-256.

---

## Resumen ejecutivo

Antes de un *Quarterly Business Review* (QBR), los equipos de **Customer Success (CSM)** y **Technical Account Management (TAM)** suelen invertir tiempo valioso consolidando métricas dispersas: fecha de renovación, adopción de licencias, tickets críticos abiertos, módulos activos y notas de la última llamada.

**`qbr-voice-briefing`** convierte un snapshot JSON de la cuenta en un resumen hablado listo para escuchar en camino a la reunión, enfocado en:

- **Preparación pre-QBR accionable:** sintetiza salud de la cuenta, renovación, uso de asientos, riesgos priorizados, oportunidades de expansión y 3 preguntas de apertura.
- **Diseño listo para producción:** separación clara entre fuente de datos (`AccountSource`), validación (`Pydantic v2`), narrativa TTS (`script_builder`), caché determinista (`AudioCache`) e integración resiliente con API externa (`CartesiaTTSClient`).
- **Control de costos y latencia:** modo `--dry-run` sin consumo de créditos y caché SHA-256 que evita llamadas repetidas a la API de voz.

---

## Arquitectura

```mermaid
flowchart LR
    A["data/sample_account.json"] --> B["JsonFileSource (AccountSource)"]
    B --> C["Validacion Pydantic (AccountData / OpenTicket)"]
    C --> D["script_builder.build_script (60-90s texto plano)"]
    D --> E{"--dry-run?"}
    E -- "Si" --> F["Imprime guion, palabras y tiempo (0 creditos)"]
    E -- "No" --> G["AudioCache.compute_key (SHA-256)"]
    G --> H{"Cache local (.cache/)"}
    H -- "HIT (archivo > 0 B)" --> I["Copia audio cacheado sin llamar API"]
    H -- "MISS" --> J["CartesiaTTSClient.synthesize (timeout + 2 retries + backoff)"]
    J --> K["AudioCache.put (escritura atomica)"]
    K --> L["output/<account_name>.wav"]
    I --> L
```

---

## Métricas reales (benchmark)

Mediciones ejecutadas en local con `data/sample_account.json` (guion en español de **193 palabras**, audio WAV PCM 16-bit 44.1 kHz, ~77 segundos):

| Escenario | Llamada a Cartesia AI | Estado de caché | Latencia (`latency_ms`) | Tamaño (`size_kb`) | Notas |
| --- | --- | --- | ---: | ---: | --- |
| `--dry-run` | No | N/A | `1.63 ms` | — | Valida esquema, genera guion (193 palabras) y mide tiempo sin consumir créditos |
| Síntesis real (1.ª corrida) | Sí | `MISS` | `6459.56 ms` | `6649.53 KB` | Genera audio WAV (~6.65 MB), guarda en `.cache/` y exporta a `output/` |
| Corrida repetida | No | `HIT` | `9.32 ms` | `6649.53 KB` | Reutiliza el audio cacheado (~**693× más rápido** vs. `MISS`, 0 créditos) |

> **Suite automatizada:** `27 passed in 0.92s` (`pytest -q`, con pruebas de validación Pydantic, generación de guion en `es`/`en`, caché SHA-256 y mocks de `CartesiaTTSClient` sin red ni créditos).

---

## Guía rápida (Quickstart)

### 1. Requisitos e instalación

- Python 3.10+
- Cuenta y API key de [Cartesia AI](https://cartesia.ai/) (solo necesaria fuera de `--dry-run`)

```bash
git clone https://github.com/amsaji/qbr-voice-briefing.git
cd qbr-voice-briefing
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

### 2. Configuración de entorno

Copia la plantilla y completa tus valores localmente (el archivo `.env` está ignorado por Git):

```bash
cp .env.example .env
```

Variables requeridas en `.env`:

```dotenv
CARTESIA_API_KEY=tu_api_key_aqui
VOICE_ID=tu_voice_id_aqui
MODEL_ID=tu_model_id_aqui
```

### 3. Ejecutar en modo `--dry-run` (sin créditos)

Valida el JSON, imprime el guion en texto plano, conteo de palabras y tiempo de ejecución:

```bash
.venv/bin/python -m src.main --input data/sample_account.json --dry-run
```

### 4. Generar el audio (con caché SHA-256)

```bash
# 1.ª ejecución: cache_status=MISS (llama a Cartesia, guarda en .cache/ y copia a output/)
.venv/bin/python -m src.main --input data/sample_account.json

# 2.ª ejecución: cache_status=HIT (reutiliza el audio en milisegundos, 0 créditos)
.venv/bin/python -m src.main --input data/sample_account.json
```

Opciones adicionales del CLI: `--cache-dir` (por defecto `.cache`) y `--output-dir` (por defecto `output`).

### 5. Ejecutar pruebas unitarias

```bash
.venv/bin/python -m pytest -v
```

---

## Decisiones de diseño

- **Desacoplamiento mediante `AccountSource`:** el loader define la interfaz abstracta `AccountSource` con la implementación `JsonFileSource`, lo que permite conectar en el futuro un adaptador real (por ejemplo, `OdooJsonRpcSource`) sin modificar `script_builder`, `AudioCache` ni el CLI.
- **Validación temprana con Pydantic v2:** `AccountData` y `OpenTicket` normalizan campos (`language`, `priority`), rechazan fechas inválidas, conteos negativos o módulos vacíos antes de construir el guion o consumir API.
- **Guion optimizado para TTS:** `script_builder.py` produce texto plano en español (`es`) o inglés (`en`), eliminando markdown, viñetas, emojis y formatos incómodos para lectura en voz alta.
- **Caché determinista en disco (SHA-256):** la clave se deriva de `json.dumps([script, model_id, voice_id])` para evitar colisiones por separadores. Las escrituras son atómicas (archivo temporal + `fsync` + `os.replace`) y los archivos vacíos (0 bytes) se tratan como `MISS`.
- **Resiliencia e higiene de secretos en `CartesiaTTSClient`:** configura timeout explícito, deshabilita los reintentos internos del SDK para controlar de forma determinista hasta **2 reintentos con *exponential backoff*** (`0.5s`, `1.0s`) ante timeouts, errores de red, `429` y `5xx`, falla de inmediato ante errores no transitorios (`401`, etc.) y redacta la API key si apareciera en algún mensaje de error.

## Próximos pasos

- Implementar `OdooJsonRpcSource(AccountSource)` para consumir cuentas, suscripciones y tickets directamente desde Odoo.
- Agregar soporte configurable de formato (`--format wav|mp3`) y selección de voz por idioma.
- Incorporar métricas agregadas de costo estimado por briefing y logs estructurados en JSON para ejecución en lotes (*batch*).
- Añadir un workflow de CI (GitHub Actions) que ejecute `pytest` en cada pull request.
