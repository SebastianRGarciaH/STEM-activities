# TibiaMod — Órtesis modular con sensores para disfunción del tendón tibial posterior

**AAKRUTI International Student Design Competition · Dassault Systèmes SOLIDWORKS**
Categoría: *Sustainable Products for Human Wellness*

![SOLIDWORKS](https://img.shields.io/badge/SOLIDWORKS-E2231A?logo=dassaultsystemes&logoColor=white)
![Impresión 3D](https://img.shields.io/badge/Impresión%203D-TPU%20%7C%20PETG-6C3483)
![Estado](https://img.shields.io/badge/TRL-2--3-lightgrey)

TibiaMod es una órtesis de tobillo y pie, impresa en 3D y hecha a la medida del paciente, construida alrededor de una plantilla con sensores. Combina en un solo dispositivo el soporte mecánico que hoy dan productos separados (plantilla ortopédica y férula) y la medición de la marcha durante el uso diario, para que el especialista pueda dar seguimiento a la disfunción del tendón tibial posterior (PTTD) en sus etapas tempranas.

![Render de TibiaMod](evidencia/render.png)

---

## Problema

La PTTD es la causa principal de pie plano adquirido en adultos y afecta sobre todo a mujeres mayores de 40 años. Sin tratamiento, avanza por etapas hasta deformidades que requieren cirugía. En las etapas tempranas se trata de forma conservadora, con plantillas, férulas y fisioterapia, pero ese tratamiento tiene tres problemas:

| Problema | Qué pasa hoy |
|---|---|
| **Tratamiento fragmentado** | La plantilla ortopédica y la férula son productos aislados que no se comunican ni se diseñan juntos. |
| **Cadena cinética desconectada** | El arco, el retropié y el tobillo se tratan por separado, aunque una falla en uno afecta a los demás (picos de presión plantar, efecto dominó). |
| **Abandono del tratamiento** | Combinar una plantilla independiente con una férula comercial causa bulto, fricción y sudor; muchos pacientes dejan de usarlas, y el médico no tiene forma de saberlo. |

## Solución

Una órtesis **modular**: una sola estructura base a la que se agregan o cambian módulos de soporte conforme cambia la necesidad del paciente, en lugar de comprar un dispositivo nuevo. La plantilla integra sensores que registran cómo se comportan el arco y el tobillo en cada paso, y envía los datos a una aplicación para el especialista.

### Componentes

| Componente | Material / tecnología | Función |
|---|---|---|
| **Plantilla instrumentada** | TPU flexible + sensores de presión | Registra la distribución de presión plantar en el talón, el arco medial y las cabezas metatarsales |
| **Unidad de movimiento** | IMU | Mide la angulación del tobillo y la eversión del talón durante la marcha |
| **Carcasa de soporte** | PETG | Da soporte al arco, al retropié y al tobillo; sus módulos son intercambiables |
| **Electrónica** | Microcontrolador + batería + Bluetooth | Envía los datos a la aplicación |
| **Aplicación clínica** | App móvil | Guarda los datos y los muestra como tendencias para que el especialista identifique cambios |

### Flujo de uso

```mermaid
flowchart LR
    A[Escaneo 3D<br/>del pie] --> B[Modelado CAD<br/>en SOLIDWORKS]
    B --> C[Impresión 3D<br/>estructura y módulos]
    C --> D[Uso diario<br/>con sensado]
    D --> E[App clínica]
    E --> F{¿Cambió la<br/>necesidad?}
    F -->|No| D
    F -->|Sí| G[Se imprime solo<br/>el módulo nuevo]
    G --> D
```

## Diferenciación

| Característica | Plantilla ortopédica | Órtesis convencional | Plantilla instrumentada de laboratorio | **TibiaMod** |
|---|---|---|---|---|
| Soporte mecánico | Arco | Arco, retropié y tobillo | No | **Arco, retropié y tobillo** |
| Personalización anatómica | Variable | Variable | No | **Sí, desde escaneo 3D** |
| Medición biomecánica | No | No | Sí, en sesiones puntuales | **Sí, durante el uso diario** |
| Adaptación sin cambiar el dispositivo | No | No | No aplica | **Sí, por módulos** |

## Sostenibilidad

- **Menos desperdicio:** cuando cambia la necesidad del paciente se reimprime solo el módulo, no la órtesis completa.
- **Fabricación local y de bajo costo:** diseño paramétrico en SOLIDWORKS e impresión 3D con materiales comunes (TPU y PETG), sin moldes ni procesos industriales.
- **Tratamiento más eficaz:** un dispositivo cómodo y medible reduce el abandono y, con ello, el riesgo de que la enfermedad avance hasta requerir cirugía.

## Estado del proyecto

| Fase | Estado |
|---|---|
| Investigación y definición del problema | ✅ Completada |
| Diseño conceptual (órtesis modular y arquitectura de sensado) | ✅ Completada |
| Modelo CAD inicial en SOLIDWORKS | ✅ Completada |
| Prototipo físico (impresión + integración de sensores) | ⏳ Siguiente paso |
| Pruebas de banco y de marcha | ⏳ Pendiente |
| Validación clínica | ⏳ Pendiente |

## Estructura de esta carpeta

```
AAKRUTI/
├── README.md
├── cad/          ← archivos de SOLIDWORKS (.SLDPRT, .SLDASM) y exportaciones (.STEP, .STL)
└── evidencia/    ← renders, presentación y constancia de participación
```

Material presentado en la competencia:

- 📊 [Presentación](evidencia/presentacion_AAKRUTI.pdf)

## Equipo

- **Sebastián René García Herrero** — Ingeniería Biomédica, UDLAP · [@SebastianRGarciaH](https://github.com/SebastianRGarciaH)
- **Carlos Gibran Verástegui Iglesias** — Ingeniería en Robótica y Telecomunicaciones, UDLAP

## Referencias

- Kohls-Gatzoulis J., Angel J.C., Singh D., Haddad F., Livingstone J., Berry G. (2004). Tibialis posterior dysfunction: a common and treatable cause of adult acquired flatfoot. *BMJ*, 329(7478), 1328–1333. [doi:10.1136/bmj.329.7478.1328](https://doi.org/10.1136/bmj.329.7478.1328)
- Kohls-Gatzoulis J. et al. (2009). The prevalence of symptomatic posterior tibialis tendon dysfunction in women over the age of 40 in England. *Foot and Ankle Surgery*, 15(2), 75–81. [doi:10.1016/j.fas.2008.08.003](https://doi.org/10.1016/j.fas.2008.08.003)
