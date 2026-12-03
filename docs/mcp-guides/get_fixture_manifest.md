# get_fixture_manifest

Read the starting fixture and expected results for the current validation run. Call on the run endpoint returned by open_validation_run after running its first_call. This read-only tool takes no arguments.

~~~json
{"tool":"get_fixture_manifest","save":"fixture","arguments":{}}
~~~

Read structuredContent, with JSON text in content. The run_id identifies the fixture. Use inspect_fixture_file to verify current bytes or render an individual PNG.

- Read lifecycle.release.active_manifest, lifecycle.release.members, lifecycle.release.old_candidate, lifecycle.release.sidecars and lifecycle.release.untouched for starting project paths and SHA-256 pins. lifecycle.prop_release supplies an alternate layout. lifecycle.job_fixture_copy identifies the job-root copy.
- Use packet.prompt_ref and packet.workflow_ref as job-relative references. packet.expected_roles, packet.image_bindings and packet.prompt_binding define their ordered staging handoff.
- Use expected_pixels for independent placement and pixel checks. placement_box is [left, top, right, bottom] with right and bottom exclusive. Compare expected_pixels.replay_pixel_sha256 to inspect_fixture_file's image.pixel_sha256.
- Use lifecycle.mixed_review and lifecycle.first_review for review inputs. The mixed review's selected front candidate gets its pin from the verified export. Use negative_requests for the supplied invalid inputs.
