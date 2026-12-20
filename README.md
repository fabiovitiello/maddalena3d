# La Maddalena 3D — plastici stampabili dell'arcipelago

Modelli 3D pronti per la stampa dell'**arcipelago di La Maddalena** (Sardegna), generati con Python e **Blender 5.0** da dati aperti (Copernicus DEM + OpenStreetMap).

| Arcipelago — 1:75.000 | Centro di La Maddalena — 1:6.500 |
|---|---|
| ![arcipelago](docs/arcipelago_anteprima.png) | ![centro](docs/centro_maddalena_anteprima.png) |

## I modelli

Gli STL e i file `.blend` sono nella pagina **[Releases](../../releases)** (gli STL superano il limite di 100 MB del repository).

### A) Arcipelago intero — `arcipelago.stl`
- Scala orizzontale **1:75.000**, circa **208 × 216 mm**
- Rilievo **esagerato 2,5×** (in scala reale il Monte Teialone sarebbe alto 2,6 mm, così è ~9 mm)
- La Maddalena, Caprera (con il ponte della Moneta), Santo Stefano, Spargi, Budelli, Razzoli, Santa Maria e gli isolotti
- Base mare 2 mm, la terra parte 0,6 mm più in alto per marcare la costa → ideale per un **cambio colore a ~2,1 mm**
- Niente edifici: a questa scala una casa misura 0,1 mm

### B) Centro di La Maddalena — `centro_maddalena.stl`
- Scala **1:6.500**, circa **205 × 223 mm**, terreno ed edifici **in scala reale** (nessuna esagerazione)
- Cala Gavetta, i moli, il centro storico: **1.055 edifici**
- Disponibile anche diviso in `centro_maddalena_terreno.stl` + `centro_maddalena_edifici.stl` per la stampa bicolore

> ⚠️ **Le altezze degli edifici sono stimate.** OpenStreetMap non riporta altezze per La Maddalena (solo 9 edifici su ~5.700 hanno il numero di piani): l'altezza è dedotta dal tipo di edificio e dalla superficie in pianta (vedi `bld_height()` in `scripts/prep.py`).
> Il terreno Copernicus è un DSM (include case e alberi): sotto il centro abitato viene "spianato" con un filtro minimo + media per non contare due volte gli edifici.

### Consigli di stampa
- Strato 0,12 mm (soprattutto per il centro), nessun supporto necessario
- Tutte le mesh sono chiuse (manifold, zero bordi aperti)
- Gli STL del terreno sono densi (fino a ~2,6 M triangoli): gli slicer li gestiscono senza problemi

## Rigenerare i modelli

Requisiti: Python 3.10+, Blender 5.x.

```bash
pip install requests numpy tifffile imagecodecs shapely pyproj
python scripts/download.py           # DEM Copernicus (AWS) + coste ed edifici OSM (Overpass) in data/
python scripts/prep.py               # mesh in mm -> output/*.npz
blender -b -P scripts/blender_build.py -- arcipelago
blender -b -P scripts/blender_build.py -- centro_maddalena
```

`blender_build.py` produce per ogni modello: STL (in mm), file `.blend` e un'anteprima PNG.

Scala, esagerazione verticale, riquadro (lon/lat), risoluzione della griglia e altezze stimate si cambiano nel dizionario `MODELS` in cima a `scripts/prep.py`.

### Come funziona
1. **Coste**: le way OSM `natural=coastline` vengono unite; si tengono solo gli anelli chiusi (le isole), scartando la costa sarda.
2. **Terreno**: griglia regolare in UTM 32N, quote campionate (bilineare) dal Copernicus GLO-30, maschera terra/mare dalle coste OSM, poi solido chiuso con pareti e fondo.
3. **Edifici**: impronte OSM (anche multipoligoni con cortili) triangolate e estruse, appoggiate al terreno e affondate di 0,3 mm per fondersi con la base.

### Miglioramenti possibili
- Altezze reali degli edifici e terreno a 1 m dai rilievi **LiDAR della Regione Sardegna** (fascia costiera e Gallura), scaricabili dal geoportale regionale.
- Suddivisione dell'arcipelago in tessere ad incastro per stamparlo più grande.

## Licenze e attribuzioni
- **Codice** (`scripts/`): licenza MIT — vedi [LICENSE](LICENSE).
- **Modelli generati** (STL, .blend, anteprime): contengono dati derivati da OpenStreetMap e Copernicus, con le attribuzioni seguenti.
- Dati cartografici © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, disponibili con licenza **ODbL**.
- Modello altimetrico: *produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.*
