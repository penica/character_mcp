#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
export PYTHONPATH="tests"
python -m unittest -v \
    test_streamable_http.StreamableHTTPTest.test_decision_publication_native_archive_and_restart \
    test_validation_server.ValidationServiceTest.test_lifecycle_fresh_client_stops_and_resumes_with_fixture_consent \
    test_validation_server.ValidationServiceTest.test_publication_identity_blocks_stale_intent_and_registry_conflicts \
    test_regional_lifecycle.RegionalLifecycleTest.test_first_regional_release \
    test_write_recovery.WriteRecoveryTest
