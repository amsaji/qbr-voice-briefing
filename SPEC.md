# SPEC — qbr-voice-briefing (MVP)

## Objetivo

Construir una CLI en Python que transforme los datos de una cuenta SaaS (estilo Odoo) en formato JSON en un *briefing* ejecutivo hablado de 60 a 90 segundos, listo para revisión interna previa a un QBR (*Quarterly Business Review*).

> **Alcance actual:** Este *scaffold* define la estructura base, la configuración y los datos de ejemplo. La integración real con la API de Cartesia AI todavía **no** está implementada.

## Requisitos del MVP

1. **Entrada JSON de cuenta SaaS (estilo Odoo):**
   - La CLI lee un archivo JSON desde disco (por ejemplo, `data/sample_account.json`).
   - Campos esperados:
     - `account_name` (`str`): nombre comercial de la cuenta.
     - `renewal_date` (`str`, formato ISO `YYYY-MM-DD`): fecha de renovación del contrato.
     - `active_users` (`int`): usuarios activos actuales.
     - `purchased_users` (`int`): licencias contratadas.
     - `modules` (`list[str]`): módulos habilitados (estilo Odoo).
     - `open_tickets` (`list[object]`): tickets abiertos, cada uno con `priority` (`str`) y `summary` (`str`).
     - `last_call_notes` (`str`): notas breves de la última llamada de seguimiento.
     - `language` (`str`): idioma de salida del briefing (ej. `es`).

2. **Validación con Pydantic:**
   - Todos los datos de entrada se validan mediante modelos Pydantic antes de generar el guion.
   - Si el archivo falta, tiene JSON inválido o incumple el esquema (tipos, campos requeridos o rangos inválidos como usuarios negativos), la CLI debe fallar con un mensaje claro y código de salida distinto de cero.

3. **Generación de guion ejecutivo en texto plano:**
   - Produce un guion pensado para narración de **60–90 segundos** (aprox. 140–225 palabras).
   - Formato estrictamente en **texto plano**: sin Markdown, encabezados, asteriscos, comillas decorativas ni viñetas, para evitar artefactos al enviarlo a TTS.
   - Debe resumir: estado general y renovación, adopción de licencias (`active_users` / `purchased_users`), módulos en uso, tickets abiertos priorizados y contexto de la última llamada.

4. **Caché en disco por hash SHA-256:**
   - La clave de caché se calcula como el hash SHA-256 de la combinación determinista `(guion + model_id + voice_id)`.
   - Los artefactos cacheados se almacenan en `.cache/` (ignorado por Git).
   - Si existe una entrada válida en `.cache/` para el hash calculado, se reutiliza sin invocar la API de TTS.

5. **Modo `--dry-run`:**
   - La CLI soporta la bandera `--dry-run` para validar la entrada, generar y mostrar/guardar el guion en texto plano y calcular el hash de caché, **sin** consumir créditos ni llamar a la API de TTS.

6. **Configuración por entorno:**
   - Variables leídas mediante `python-dotenv` desde `.env` (plantilla en `.env.example`):
     - `CARTESIA_API_KEY`
     - `VOICE_ID`
     - `MODEL_ID`

7. **Salidas y artefactos locales:**
   - Archivos de audio o guiones generados se guardan en `output/` (ignorado por Git).
   - La caché de síntesis se guarda en `.cache/` (ignorado por Git).

## Estructura del proyecto

```text
qbr-voice-briefing/
├── .env.example
├── .gitignore
├── LICENSE
├── README.md
├── SPEC.md
├── requirements.txt
├── data/
│   └── sample_account.json
├── src/
│   └── __init__.py
└── tests/
    └── .gitkeep
```
