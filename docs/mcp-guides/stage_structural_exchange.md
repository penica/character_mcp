# Stage a structural exchange

Start a standalone job endpoint with `python server.py --edit-root /path/to/disposable-job --enable-structural-exchange`. Call `get_context({})` and use its guide call for `stage_structural_exchange`. Read `character://schemas/structural_exchange/v1` with MCP `resources/read`, or open the [v1 JSON Schema](../schemas/structural_exchange.v1.schema.json). The tool and resource require the explicit startup flag and a standalone job root.

## Build a packet

Pin the exact UTF-8 manifest bytes and every member by SHA-256. All source paths are POSIX paths relative to the same job root. Symlinks and traversal are rejected. Include at least one member. Write dimensions, frame numbers, and triangle indices as JSON integers without decimal points or exponents. The shared canvas applies to every raster. Rows may start at the top or bottom, with columns always running left to right. Array samples are tightly packed, little-endian, and pixel-interleaved with no header, stride, or padding.

World orientation declares handedness, distinct signed up and forward axes, and meters per scene unit. Both camera matrices are row-major and act on column vectors. Camera-local coordinates use +X right, +Y up, and −Z forward. `world_from_camera` maps camera to world and `clip_from_camera` maps camera to homogeneous clip coordinates. Divide by W for NDC. Declare the projection type and NDC depth convention. The tool checks matrix shape, finite values, invertibility and affine structure where applicable. Supply camera calibration and scene alignment from your producer.

| Member | Accepted source and interpretation | Explicit conditioning recipe |
| --- | --- | --- |
| `beauty` | RGB or RGBA PNG, 8 or 16 bits per sample. Declare `srgb`, `linear-srgb` or `embedded-icc`. PNG alpha is straight when present. | Source bytes only |
| `float_depth` | `f32le` or `f64le`, one finite nonnegative sample in scene units. `camera_z` means negative camera-local Z. `ray_distance` means distance along the producer's camera ray. | `depth_linear_v1` with finite `near` and `far` bounds and `near_white` or `near_black` polarity |
| `relative_depth` | Gray8/Gray16 PNG or `f32le`/`f64le` in [0,1]. Declare `near_white` or `near_black`. | `unit_interval_v1`, retaining source polarity |
| `camera_normals`, `world_normals` | RGB8 XYZ encoded across [−1,1], or three `f32le`/`f64le` XYZ samples in [−1,1]. Components use the coordinate space in the role name. | `signed_xyz_v1` |
| `object_segmentation`, `material_segmentation` | Gray8/Gray16 PNG integer samples or `u32le`. Declare every observed ID in `labels`. ID zero may be assigned to background. | `id_rgb24_v1`, exact ID packed into R, G, B from most to least significant byte |
| `alpha` | Gray8/Gray16 PNG or `f32le`/`f64le` coverage in [0,1], zero transparent. | `unit_interval_v1` |
| `pose` | `pose.v1` JSON with a `joints` object mapping names to world-space XYZ triples. | Source bytes only |
| `scene` | `scene.v1` JSON with an integer `frame` and a `world_from_object` object mapping names to affine matrices. | Source bytes only |
| `mesh` | `mesh.v1` JSON with world-space XYZ `vertices` and zero-based, three-index `triangles`. Preserve the source winding in the declared world convention. | Source bytes only |

Each member declares `sample_class` as `color`, `structural`, or `metadata`, and includes a `provenance` object with `kind` and a producer/method description. Keep `estimated` depth distinct from `rendered` depth. Use `authored` or `synthetic` where applicable. These are producer declarations and remain attached to derivatives. Structural PNG samples must be untagged and opaque. Bake any EXIF rotation into the raster and remove the EXIF chunk before pinning it. Beauty encoding is recorded without color conversion. An embedded ICC declaration requires a PNG iCCP chunk.

## Validate and stage

Create the [asymmetric 2×2 fixture](../../examples/structural_exchange_fixture.py) from the repository root with the server's Python environment.

```bash
job=$(mktemp -d)
python -m examples.structural_exchange_fixture "$job"
python server.py --port 8876 --edit-root "$job" --enable-structural-exchange
```

Connect to `http://127.0.0.1:8876/mcp`. Pass the exact JSON arguments printed by the fixture to `stage_structural_exchange`. The default `operation` is `validate`. It returns `validated`, source and prospective conditioning pins, and `plan_sha256` without creating files. For stage, resubmit the same manifest pin, `"operation": "stage"`, and `"expected_plan_sha256"` set to the returned digest.

Stage returns `verified`, the sealed `packet_path` under `artifact-packets/structural_exchange/`, and a job-relative receipt pin. The manifest, source, and conditioning paths inside the receipt are relative to that packet. The copied source manifest keeps its original job-relative references. Use the receipt to find byte-exact copies after moving the packet. Only use entries in `members.<role>.conditioning` as converted inputs. The receipt records the input format, provenance, conversion parameters, mode, bit depth, clipping count and output pin. Conditioning readiness is recipe-specific. In particular, RGB24 IDs are categorical values and require consumers that preserve bytes and use nearest-neighbor sampling if resizing.

Every derivative uses the same dimensions, with rows flipped only for bottom-left sources. Depth is clipped to the declared endpoints, linearly mapped to [0,1], then inverted for near-white. Gray8/Gray16 unit maps divide by the full-scale sample value before quantization. Signed XYZ maps each component from [−1,1] to [0,1] without renormalizing vectors or changing their coordinate space. Unit values quantize to 8 bits with `floor(255 × value + 0.5)`. Relative depth and alpha are range-checked. RGB24 accepts IDs through 16,777,215. Omit conversion for larger IDs and keep the original u32 map. The converter applies no color management, resizing, implicit scaling, or normal-space conversion.

## Compatibility and recovery

The native decoder covers exactly the PNG layouts in the table. The array decoder uses Python's standard library. V1 has no EXR/OpenEXR or multilayer EXR decoder, RGB16 structural PNG sample decoder, TIFF/HDR/PFM decoder, NumPy NPY/NPZ importer, JPEG/WebP decoder, Cryptomatte resolver, or OBJ/glTF/FBX/Blend importer. PNG palette/animated input, half-float or big-endian arrays, ICC conversion, normal-space transforms and depth estimation are unsupported. Export a supported source upstream and generate a new pin. For RGB16 normals, export packed signed float XYZ to preserve precision. Beauty RGB16/RGBA16 is supported for byte-exact staging only. Use separate metadata to preserve producer-specific data outside this schema.

Limits are 256 KiB for the manifest, 1 MiB per metadata member, 16 MiB per source or conditioning PNG, 32 MiB per raw array, 4,194,304 pixels across the shared canvas, and 64 MiB total for sources, derivatives and receipt before the packet seal. Split large exchanges into separate views or re-export within these limits. Replace nonfinite depth sentinels upstream using an agreed finite representation and an explicit coverage map when needed.

On a stale pin, restore the pinned bytes or update the manifest and revalidate. Retry a stage with the original inputs and plan digest. Stage rechecks pins and verifies the entire existing packet byte-for-byte before reusing it. If a folder conflicts, preserve it for inspection and move it out of the packet location before retrying. Verify a completed packet independently by checking the receipt pin and its member pins. A changed schema version, converter recipe, parameters, or encoded derivative must be evaluated using a fresh validation result.
