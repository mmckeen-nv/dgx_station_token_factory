# Geographic source record

The operator acquired six one-kilometre districts using a reproducible uniform six-of-ten city draw (seed 20261119). This is a geographic test collection, not a statistically representative deployment survey. The city list, bounding boxes, exact source hashes and retrieval receipts are beside this file. Worker agents retain their offline boundaries; the operator downloaded these bounded public inputs.

## Buildings and streets

[Overture Maps release 2026-11-18.0](https://docs.overturemaps.org/getting-data/cloud-sources/), queried with the [official Python client](https://docs.overturemaps.org/getting-data/overturemaps-py/), supplies building footprints, building parts and transportation segments. All original per-feature source attribution is retained in the raw GeoJSON and the derived scenes. The [schema](https://docs.overturemaps.org/schema/v1.18.0/reference/buildings/building/) defines height, base height, floor counts and optional facade labels.

© OpenStreetMap contributors, Overture Maps Foundation. Buildings and transportation are distributed under ODbL1.0; other contributing sources retain their respective notices. See [Overture attribution](https://docs.overturemaps.org/attribution/). Raw source extracts and transformation code accompany the derived scene, rather than hiding the derivative geographic database inside a visualization. Some Boston height attributes originate from USGS lidar; this is recorded in each feature's sources.

The 3D representation is an explicitly approximate LOD1 exterior envelope. Parent/building-part overlaps are partitioned into non-overlapping plan cells by descending top-height order. Exterior rings, courtyard holes and full-precision metric vertices are retained. This is not reconstruction of interiors, balconies, window layers or detailed roof surfaces. Raw facade labels are mapped to representative ITU material families; unknown labels are explicitly assumed concrete. Every electromagnetic thickness is an assumption, not measured construction data. Missing heights are tagged as either 3.2m/storey inference or a12m unknown-height placeholder. The UI exposes the source/inferred/assumed distinction; scientific conclusions require sensitivity analysis.

Coordinates are WGS84 longitude/latitude transformed to a local azimuthal-equidistant metric frame at the recorded origin. x is east, y north, z up. Viewer and solver use the exact same exported coordinates and city-file hash. Sampled city input is data, not an agent-authored experiment.

## Terrain

[Mapzen Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) provides the initial public terrain source. Its [Terrarium format](https://www.mapzen.com/blog/terrain-tile-service/) decodes as R×256+G+B/256−32768 metres. Underlying resolutions and dates vary; zoom level does not establish source accuracy. Raw tiles and request hashes are preserved. Attribution includes Mapzen, USGS3DEP/GMTED/SRTM and other listed source providers; [complete source terms](https://github.com/tilezen/joerd/blob/master/docs/attribution.md).

Terrain is sampled into a49×49 metric mesh over a1.3km envelope. The solver and viewer use the same lower-left→upper-right triangle diagonal. Device heights use that piecewise-triangular surface, rather than a different interpolation. Buildings use a flat foundation at their footprint representative-point elevation; this approximation is recorded.

Seattle's original tiles contained invalid spikes below−22km. Those were rejected. Seattle's entire terrain layer was replaced with a bounded512×512 floating-point export from the official [USGS National Map3DEP ImageServer](https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer). Its data range was−0.36to103.10m; no smoothing or fabricated replacement samples were used. Building bases and road elevations were re-anchored to that source. The export request, response extent, raw GeoTIFF and hashes remain under raw/seattle-usgs. USGS data are public domain.

## Imagery

Boston includes official [MassGIS2025 aerial imagery](https://www.mass.gov/info-details/massgis-data-2025-aerial-imagery) as a contextual ground layer. MassGIS states no use restrictions. Attribution: MassGIS (Bureau of Geographic Information), Commonwealth of Massachusetts EOTSS. Twelve bounded imagery tiles were reprojected to the same local metric map. The source tiles, hashes and resampling code are retained. The texture is not used to infer material properties and is not the propagation mesh.

Other cities use their real geometry and mapped roads without fabricated satellite textures. Additional dated imagery can be added only with suitable source licences and coordinate alignment.


## Vertical occupancy correction, 2026-11-19

The first conversion incorrectly added OpenStreetMap `min_height` to its already ground-to-roof `height`, and plan-only clipping removed lower stacked parts. Raw source attributes and original inputs/results remain in the audit. Revision `source-vertical-occupancy-v2` partitions overlapping footprints, normalizes source vertical intervals, and unions touching occupied intervals while preserving actual air gaps. All raised parts in the sampled extracts identify OpenStreetMap as their source. [OSM min_height semantics](https://wiki.openstreetmap.org/wiki/Key:min_height) and [Simple 3D Buildings](https://wiki.openstreetmap.org/wiki/Simple_3D_Buildings) define height from ground to the top; this differs from generic wording in the [Overture schema](https://docs.overturemaps.org/schema/v1.18.0/reference/buildings/building_part/). Per-cell source semantics are retained. The Boston regression tower is155m above ground, not298m. Foundations are shared per parent and sampled from the exact terrain mesh. This is source normalization, not independent site surveying.
