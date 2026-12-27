# Securitas Solred

Aplicación gráfica multiplataforma (escritorio, web y móvil) desarrollada con
**Python y Flet** que muestra un mapa interactivo de las estaciones de servicio
de la red Solred en España. Los datos se descargan la primera vez desde un CDN
(≈3 085 estaciones), se guardan en el dispositivo y se actualizan
automáticamente cuando el CDN publica una nueva versión.

## Funcionalidades

- **Datos actualizados desde el CDN**: descarga inicial, caché local persistente
  y comprobación automática de nuevas versiones al iniciar la app.
- **Mapa interactivo** con teselas de OpenStreetMap (`flet-map`).
- **Geolocalización**: al iniciar solicita permisos, obtiene la ubicación del
  dispositivo, centra el mapa y sigue los cambios de posición en tiempo real
  (`flet-geolocator`).
- **Agrupación (clustering) dinámica**: las estaciones se agrupan en píxeles
  Web Mercator según el zoom y se recalculan con retardo (*debounce*) al mover
  el mapa. Las teselas se cargan por zona visible con margen de precarga.
- **Ficha de estación**: al pulsar un marcador individual se abre una hoja
  inferior con dirección, horario, servicios y precios de combustibles
  (Gasolina 95 y Diésel, con/sin IVA y descuentos).
- **Navegación**: abre la ruta en la app nativa (`geo:`) en Android/iOS o en
  Google Maps web como alternativa/fallback.

## Stack tecnológico

| Área | Tecnología |
|------|-----------|
| Lenguaje | Python ≥ 3.10 (tipado estático, `from __future__ import annotations`) |
| UI | Flet ≥ 1.2.0 (componentes con `@ft.component`, hooks `use_memo`/`use_state`/`use_effect`) |
| Mapa | `flet-map` 1.2.0 + teselas OpenStreetMap |
| Ubicación | `flet-geolocator` 1.2.0 |
| Datos | GeoJSON descargado del CDN y cacheado con `ft.FileStorage` |
| Red | `httpx` para la descarga y actualización del GeoJSON |
| Pruebas | pytest con `asyncio_mode = "auto"` (`flet[test]`) |
| Herramientas dev | `flet-cli`, `flet-desktop`, `flet-web` |

## Estructura del proyecto

```text
.
├── pyproject.toml              # Dependencias, configuración de pytest y de Flet
├── README.md
├── LICENSE
├── src/                        # Código de la aplicación (path de la app Flet)
│   ├── main.py                 # Punto de entrada
│   ├── views/
│   │   └── home_view.py        # Vista principal (header + mapa)
│   ├── components/
│   │   ├── app_header.py       # Encabezado con título y logotipo
│   │   ├── osm_map.py          # Mapa, marcadores, clustering y diálogo de ficha
│   │   └── poi_details_sheet.py# Hoja de detalles de estación y formato de precios
│   ├── services/
│   │   ├── poi_data_service.py # Descarga CDN, caché local y actualizaciones
│   │   ├── poi_service.py      # Parseo GeoJSON e índice espacial en memoria
│   │   ├── poi_cluster_service.py # Proyección, teselado y clustering + controlador
│   │   ├── location_service.py # Permisos, ubicación actual y seguimiento
│   │   └── navigation_service.py # Generación de URLs y apertura de navegación
│   └── assets/
│       ├── Securitas_AB_logo.svg # Logotipo del encabezado
│       ├── icon.svg              # Icono fuente de la app (todas las plataformas)
│       ├── icon.ico              # Icono de ventana en Windows (desarrollo)
│       ├── favicon.png           # Favicon web (desarrollo)
│       └── icons/                # Iconos PWA/Apple touch (desarrollo web)
└── tests/                      # Pruebas unitarias de los servicios y la hoja de detalles
```

> Directorios generados/ignorados: `.venv/`, `build/`, `src/.flet/`, cachés de
> Python y de pytest.

## Arquitectura

Separación en capas **vistas → componentes → servicios**, con estado local de
UI mediante hooks de Flet 1.x:

- **Entrada**: `src/main.py` define `main(page)` y registra `HomeView` con
  `page.render(HomeView)`.
- **Vistas**: `HomeView` compone `AppHeader` y `OsmMap`; gestiona el ciclo de
  vida de la geolocalización (`use_effect`) y el recentrado del mapa mediante
  una `ft.Ref`.
- **Componentes**: `OsmMap` mantiene la cámara (centro, zoom, tamaño), agrupa
  eventos y refresca los clusters; convierte nodos en marcadores o grupos; al
  pulsar abre `poi_details_sheet` o hace zoom. `AppHeader` y
  `poi_details_sheet` son componentes presentacionales.
- **Servicios** (lógica pura, testeable y sin UI):
  - `PoiDataService`: descarga el GeoJSON desde
    `http://ea7dfh.com/estaciones_servicio.geojson`, lo valida y lo guarda con
    `ft.FileStorage` junto a sus metadatos (`ETag`, `Last-Modified`, `sha256`).
    En ejecuciones posteriores usa peticiones condicionales y conserva la caché
    si falla la red o el nuevo archivo no es válido.
  - `PoiRepository`: parsea y normaliza el GeoJSON (desde disco o memoria) a
    dataclasses inmutables (`Poi`, `FuelPrice`) y ofrece consultas por
    rectángulo geográfico y por tesela Web Mercator usando búsqueda binaria
    sobre latitudes.
  - `PoiMapController` / `cluster_points`: proyecta a píxeles Web Mercator,
    gestiona teselas activas y devuelve `MapCluster` (estación individual o
    grupo con contador).
  - `LocationService`: encapsula permisos y seguimiento de `flet-geolocator`,
    traduciendo errores a mensajes de usuario (`LocationError`).
  - `NavigationService`: construye URLs `geo:`/Google Maps y usa
    `ft.UrlLauncher`; acepta un `Protocol` inyectable para pruebas.

**Flujo de datos**: CDN → `PoiDataService` → caché local + `PoiRepository` →
`PoiMapController` → `MapCluster` → marcadores de `OsmMap` → ficha de estación /
navegación externa. En el primer arranque sin caché se muestra una pantalla de
carga; si la descarga falla se ofrece reintentar. Si ya hay datos locales, el
mapa aparece de inmediato y la actualización se aplica en segundo plano cuando
termina.

## Ejecución

```bash
# App de escritorio
uv run flet run

# App web
uv run flet run --web
```

## Pruebas

```bash
.venv/bin/python -m pytest
```

## Compilación

```bash
flet build apk -v      # Android
flet build ipa -v      # iOS
flet build macos -v    # macOS
flet build linux -v    # Linux
flet build windows -v  # Windows
flet build web -v      # Web
```

La configuración de Flet en `pyproject.toml` declara `org = "com.mycompany"`,
`product = "repsoldsc"`, `path = "src"` y el permiso `location`.

## Licencia

El código fuente de esta aplicación se publica bajo la licencia **MIT**
(permisiva, ver archivo `LICENSE`), con las siguientes excepciones:

- **Logos y marcas**: los logotipos, nombres comerciales y signos distintivos
  (incluidos Securitas, Solred y cualquier marca de terceros) son propiedad de
  sus respectivos titulares y quedan excluidos de la licencia de código.
- **Datos**: los datos de estaciones de servicio descargados desde el CDN
  proceden de sus fuentes originales y no están cubiertos por la licencia MIT;
  se incluyen solo con fines informativos.
- **Mapa**: las teselas y la atribución del mapa son © OpenStreetMap
  contributors y están sujetas a la licencia ODbL.

La licencia MIT se aplica únicamente al código propio de la aplicación.
