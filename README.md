# Condición del Sistema Energético Colombiano

En este dashboard reune algunas de las métricas claves del sistema energético colombiano en un sólo lugar. A partir de los datos públicos tomados de la API de XM, se presenta un resumen de variables sistémicas como aportes, precio spot, demanda, junto con algunas métricas más específicas como aportes y almacenamientos regionales, y de algunos embalses relevantes del sistema colombiano-

### [Ver el tablero → condicion-sistema-energetico.vercel.app](https://condicion-sistema-energetico.vercel.app/)

## ¿Por qué este proyecto?

Si bien la información del sistema energético colombiano presentada en este dashboard es pública, consultar la información de embalses, aportes, demanda y precio requiere consultar varias páginas y recursos. Par facilitar la lectura y análisis de datos, este dashboard centraliza en un único recurso la lectura diaria y mensual de estas variables.
Espero que este recurso pueda ser especialmente útil durante el acutal fenómeno de El Niño, el cuál ha llevado discutiblemente al sistema energético colombiano a su mayor estrés en lo que respecta al planeamiento energético; aportes sostenidos por debajo de la media histórica, necesidad de generación térmica sostenida en niveles cercanos a la disponibilidad total, y precios de bolsa con volátiles, que además pueden llegar presentar promedios mensuales sostenidos por encima de escasez.

Resumir toda esta información en un único recurso permite entender mejor la relación entre variables, y llevar su trazabilidad de manera más sencilla y eficiente.

## ¿Qué se puede consultar?

El dashboard se compone de dos tableros, y es posible navegar entre ellos sin ningún tipo de restricción.

| Tablero | Contenido |
|---|---|
| [**Resumen del sistema**](https://condicion-sistema-energetico.vercel.app/) | Demanda, aportes, volumen útil, precio de bolsa y generación por tecnología. Incluye la variación frente al promedio de los 10 días anteriores. |
| [**Aportes y embalses**](https://condicion-sistema-energetico.vercel.app/hydro) | Aportes hídricos y volumen útil del sistema, por región y para los ríos y embalses más relevantes. |

Ambos tableros permiten elegir el período, alternar entre vista diaria y mensual, y ver los aportes en GWh o como porcentaje de la media histórica (%MH).

## ¿Cómo funciona?

```mermaid
flowchart LR
    XM[API de XM] --> GA[GitHub Actions<br/>actualización diaria]
    GA --> DB[(Neon<br/>PostgreSQL)]
    DB --> API[Vercel<br/>API en FastAPI]
    API --> WEB[Vercel<br/>tablero en Next.js]
```

| Componente | Función |
|---|---|
| **API de XM** | Fuente de los datos, consultada en Python con `pydataxm`. |
| **GitHub Actions** | Ejecuta la actualización todos los días, programada para las 6:00 a. m. (hora de Colombia). También vuelve a consultar los días recientes para incorporar las correcciones de XM. |
| **Neon** | Base de datos PostgreSQL con los registros diarios y mensuales. |
| **Vercel** | Aloja la API (FastAPI) y el tablero (Next.js, React y Recharts). |

## Limitaciones

- **Disponibilidad del servicio.** El proyecto funciona con los planes gratuitos de Vercel y Neon. Si se alcanzan sus límites de uso, el tablero podría quedar temporalmente fuera de servicio o dejar de actualizarse.
- **Dependencia de la fuente.** Los datos provienen directamente de la API de XM. Su disponibilidad, puntualidad y exactitud dependen de esa fuente, por lo que los retrasos, interrupciones o inconsistencias en ella pueden reflejarse en el tablero.
- **Datos preliminares.** XM publica algunas variables con varios días de rezago y puede corregirlas después. La demanda reciente que aún parece incompleta (al 1-ene-2027) se muestra con línea punteada y no se incluye en los indicadores.

> **Aviso:** este es un proyecto personal e independiente, sin afiliación con XM o ninguna otra compañía. Su propósito es informativo y no reemplaza las publicaciones oficiales. Para decisiones operativas, comerciales o regulatorias, consulte directamente a [XM](https://www.xm.com.co/).

## Stack Técnico

```text
ingestion/            Carga histórica y actualización diaria desde XM
database/schema.sql   Tablas de PostgreSQL
backend/              API en FastAPI
frontend/             Tablero en Next.js
tests/                Pruebas de la API y la ingestión, sin conexión a XM ni a la base de datos
```

Para preparar el entorno de Python (PowerShell, desde la raíz del repositorio):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env   # luego, completar DATABASE_URL y API_KEY
```

Las pruebas se ejecutan por separado:

```powershell
.\.venv\Scripts\python.exe tests\test_api.py
.\.venv\Scripts\python.exe tests\test_backfill_offline.py
.\.venv\Scripts\python.exe tests\test_update_offline.py
```

La documentación de cada componente (en inglés) está en [`ingestion/`](ingestion/README.md), [`backend/`](backend/README.md) y [`frontend/`](frontend/README.md).

## Contacto

Los comentarios, sugerencias y reportes de errores son bienvenidos en la sección de [Issues](https://github.com/STorresFranco/XM_system_Condition/issues).
