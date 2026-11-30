# MAIA — Plataforma de Visualización Interactiva para el Monitoreo de la Calidad del Aire

**My Air Insight Assistant**

![MUTVI 2026](https://img.shields.io/badge/4°%20MUTVI-2026-0D9488)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=black)
![Supabase](https://img.shields.io/badge/Supabase-3ECF8E?logo=supabase&logoColor=white)
![Leaflet](https://img.shields.io/badge/Leaflet-199900?logo=leaflet&logoColor=white)
![Vercel](https://img.shields.io/badge/Vercel-000000?logo=vercel&logoColor=white)

MAIA es una plataforma web que convierte datos de estaciones de monitoreo atmosférico en información visual y accionable: un mapa interactivo con el índice de calidad del aire (AQI) en tiempo casi real, un dashboard con el historial de cada estación, recomendaciones personalizadas según el perfil de salud del usuario y alertas por correo cuando la calidad del aire empeora.

El proyecto fue presentado como ponencia en el **4° Coloquio Internacional Multidisciplinario y Transdisciplinario de Visualización de la Información (MUTVI 2026)**, organizado por la UAM Azcapotzalco.

---

## Problema

Según la Organización Mundial de la Salud, el 99% de la población mundial respira aire que supera los niveles recomendados de contaminación. Los datos de calidad del aire existen y son públicos, pero suelen presentarse como tablas de concentraciones (µg/m³, ppb) que la mayoría de las personas no sabe interpretar. MAIA busca cerrar esa brecha: traducir esos datos en un mensaje claro sobre qué tan seguro es el aire en tu ubicación y qué hacer al respecto.

## Funcionalidades

| Módulo | Descripción |
|---|---|
| **Mapa interactivo** | Estaciones de monitoreo georreferenciadas, coloreadas según su categoría de AQI. |
| **Dashboard** | Gráficas del historial de concentraciones y AQI por estación. |
| **Estación más cercana** | Ubica al usuario y calcula su estación más próxima con la fórmula de Haversine. |
| **Perfil de salud** | El usuario indica condiciones de riesgo; el perfil se guarda localmente en el navegador (`localStorage`). |
| **Recomendaciones** | Mensajes personalizados según el AQI actual y el perfil de salud (`getRecommendationsByAQI()`). |
| **Alertas por correo** | Notificaciones automáticas cuando el AQI supera el umbral relevante para el usuario. |

## Evidencia

| Mapa interactivo | Dashboard |
|---|---|
| ![Mapa interactivo](evidencia/mapa.png) | ![Dashboard](evidencia/dashboard.png) |

| Perfil de usuario | Alerta por correo |
|---|---|
| ![Perfil](evidencia/cuenta.png) | ![Correo de alerta](evidencia/correo.png) |

Material presentado en el coloquio:

- 📊 [Presentación](evidencia/MAIA_MUTVI2026.pptx)
- 🖼️ [Infografía](evidencia/MAIA_infografia.pdf)

## Arquitectura

```mermaid
flowchart LR
    A[AirNow API] -->|ingesta| B[(Supabase<br/>PostgreSQL)]
    B --> C[Frontend<br/>HTML · CSS · JS]
    C --> D[Leaflet.js<br/>mapa]
    C --> E[Chart.js<br/>dashboard]
    B --> F[Supabase<br/>Edge Function]
    F --> G[Resend API<br/>alertas por correo]
```

El frontend se sirve desde la CDN de Vercel.

## Fundamento matemático

### 1. NowCast (EPA)

Las lecturas horarias de partículas fluctúan mucho, así que se usa el promedio ponderado NowCast de la EPA, que da más peso a las horas recientes. Con las concentraciones de las últimas 12 horas $c_1$ (más reciente) a $c_{12}$:

$$
w^{*} = \frac{c_{\min}}{c_{\max}}, \qquad w = \max\left(w^{*},\ 0.5\right)
$$

$$
\text{NowCast} = \frac{\sum_{i=1}^{12} w^{\,i-1}\, c_i}{\sum_{i=1}^{12} w^{\,i-1}}
$$

Si las concentraciones son estables, $w \to 1$ y el resultado se acerca a un promedio simple; si cambian bruscamente, $w$ baja y domina la lectura más reciente.

### 2. Índice de Calidad del Aire (AQI)

La concentración se convierte a AQI por interpolación lineal entre los puntos de corte (*breakpoints*) de la EPA:

$$
I = \frac{I_{hi} - I_{lo}}{C_{hi} - C_{lo}}\,\left(C - C_{lo}\right) + I_{lo}
$$

donde $C$ es la concentración, $[C_{lo}, C_{hi}]$ el intervalo de concentración que la contiene e $[I_{lo}, I_{hi}]$ el intervalo de AQI correspondiente.

| AQI | Categoría | Color |
|---|---|---|
| 0 – 50 | Buena | 🟢 Verde |
| 51 – 100 | Moderada | 🟡 Amarillo |
| 101 – 150 | Dañina para grupos sensibles | 🟠 Naranja |
| 151 – 200 | Dañina | 🔴 Rojo |
| 201 – 300 | Muy dañina | 🟣 Morado |
| 301 + | Peligrosa | 🟤 Granate |

### 3. Distancia de Haversine

Para encontrar la estación más cercana al usuario se calcula la distancia sobre la superficie terrestre ($r \approx 6371$ km):

$$
d = 2r \arcsin\left(\sqrt{\sin^2\left(\frac{\Delta\varphi}{2}\right) + \cos\varphi_1 \cos\varphi_2 \sin^2\left(\frac{\Delta\lambda}{2}\right)}\right)
$$

### 4. Lectura más reciente por estación

Para no traer todo el historial al mapa, la base de datos devuelve solo la última lectura de cada estación con `DISTINCT ON` de PostgreSQL (ejemplo del patrón):

```sql
SELECT DISTINCT ON (station_id) *
FROM readings
ORDER BY station_id, observed_at DESC;
```

## Stack

| Capa | Tecnología |
|---|---|
| Datos | AirNow API |
| Base de datos | Supabase (PostgreSQL) + Edge Functions |
| Frontend | HTML, CSS, JavaScript |
| Visualización | Leaflet.js, Chart.js |
| Notificaciones | Resend API |
| Despliegue | Vercel |

## Código fuente

MAIA se originó en el **NASA Space Apps Challenge 2025** (equipo STEM UDLAP). El repositorio original es:
[AngelGab3/Nasa-Space-App-Challenge-2025---STEM-UDLAP](https://github.com/AngelGab3/Nasa-Space-App-Challenge-2025---STEM-UDLAP)

## Estructura de esta carpeta

```
4TO-MUTVI/
├── README.md
├── codigo/       ← código de la plataforma
└── evidencia/    ← capturas, presentación, infografía y constancia
```

## Autores

- **Sebastián René García Herrero** — Ingeniería Biomédica, UDLAP · [@SebastianRGarciaH](https://github.com/SebastianRGarciaH)
- **Dra. Osiris Díaz Torres** — Departamento de Ingeniería Química, Alimentos y Ambiental, UDLAP

## Referencias

- U.S. EPA. *Technical Assistance Document for the Reporting of Daily Air Quality – the Air Quality Index (AQI)*.
- U.S. EPA / AirNow. *NowCast: How is the NowCast calculated?* — [airnow.gov](https://www.airnow.gov/)
- Organización Mundial de la Salud. *Ambient (outdoor) air pollution* — [who.int](https://www.who.int/news-room/fact-sheets/detail/ambient-(outdoor)-air-quality-and-health)
