# inspect_fixture_file

Independently reopen a regular file in the current validation run. Supply root as job or project and a portable path relative to that root, using fixture paths or prior tool results. The tool rejects absolute paths, traversal, and symlinks.

For a single-frame PNG, optionally supply pixels as up to 64 [x, y] integer pairs. Coordinates start at [0, 0] at the top left of the original decoded image and must be inside its bounds. Omit pixels for other files. The read limit is 1 MiB for JSON and 16 MiB for other files. PNGs are also limited to 4,194,304 decoded pixels.

These examples use fixture from get_fixture_manifest. Substitute each whole string beginning with $ with the referenced value before calling MCP.

~~~json
{"tool":"inspect_fixture_file","save":"starting_manifest","arguments":{"root":"project","path":"$fixture.lifecycle.release.active_manifest.path"}}
~~~

~~~json
{"tool":"inspect_fixture_file","save":"starting_pixels","arguments":{"root":"job","path":"$fixture.rgba_base.path","pixels":[[0,0],[4,3]]}}
~~~

Read structuredContent.root, path, byte_count and sha256 for the stored file. For JSON, read structuredContent.json. For PNG, image contains mode, width, height, samples in request order and pixel_sha256 over the decoded pixel bytes. Compare file pins to sha256 and decoded pixel pins to image.pixel_sha256.

The content array includes a JSON text block and, for PNG, a native image/png block. Use structuredContent.preview.width and preview.height for the displayed dimensions. preview.reduced indicates whether the image was downscaled. Hashes and samples always describe the original file and decoded pixels.

Invalid, unreadable or oversized inputs return MCP tool errors with text. Correct the path, root or coordinates using the manifest or prior tool result.
