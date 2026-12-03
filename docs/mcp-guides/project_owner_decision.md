# Discover a project review and record the owner’s decision

These tools require a bound project with allow_project_lifecycle enabled and an
exact release_root from revision_roots. The working directory must appear in
candidate_dirs. Use project-relative paths except for derived_files[].review_path,
which is relative to the sealed packet. An external derivative destination needs
an operator grant for the exact release, path, and SHA-256.

1. Seal the exact ordered selection with prepare_approval_set and project_id.
   To resume from a fresh session, call discover_project_reviews with project_id,
   release_root, candidates_path and release_version. List results provide
   manifest pins ordered by selection ID. Use next_after as after for another
   page. With selection_id, the tool verifies the sealed copies and returns the
   v1 manifest, including the selected member order, source pins, carry-forward
   evidence and optional overview. Supply expected_review_manifest_sha256 to
   verify a previously saved manifest pin. active_manifest_sha256 is the current
   release manifest pin, or null for an absent manifest. A list entry is a
   discovery pointer. Use the exact get before showing the review to the owner.
2. Call plan_publication_intent with project_id, release_root and publication.
   The following shows the shape for a first release. Substitute the sealed
   manifest path and actual hashes. For a supersession, use publication_kind
   "supersession", the exact expected_current_manifest_sha256 and any required
   prior_derived_pins to reconcile historical external files.

   ~~~json
   {
     "project_id": "fixture",
     "release_root": "Release",
     "publication": {
       "review_manifest_path": "Release/Candidates/_For_Approval/v1.0/<selection-id>/REVIEW_MANIFEST.json",
       "review_manifest_sha256": "<review-manifest-sha256>",
       "release_version": "v1.0",
       "publication_kind": "first",
       "derived_files": [{
         "review_path": "members/side.png",
         "published_path": "Release/preview_v1.0.png",
         "sha256": "<selected-side-sha256>",
         "role": "preview"
       }]
     }
   }
   ~~~

   Present the ordered selection and the complete publication_intent, including
   its digest, destinations, archive and retirements. The read-only plan uses
   publication preflight and verifies the original candidate files as well as
   their sealed copies. Candidate or release drift requires reconciliation and
   a fresh plan. Sealed review reads remain available after source changes.
3. After the owner gives an actual instruction, call record_project_owner_decision
   with the same plan arguments and add request_id, publication_intent_sha256
   and attestation. Keep the owner’s actual wording. The caller attests to the
   owner’s identity, date and instruction. The service relies on that account.

   ~~~json
   {
     "request_id": "owner-1",
     "publication_intent_sha256": "<digest from plan>",
     "attestation": {
       "mode": "caller_attested",
       "decision": "approve",
       "scope": "release_and_derivatives",
       "owner": "Fixture owner",
       "date": "2026-01-03",
       "instruction": "Release the selected rear and side images with the side preview."
     }
   }
   ~~~

   Use decision "reject" for a rejection. Scope "art_only" covers the selected
   art. Scope "release" covers the release plan when it has zero derivative
   entries, including the archive and retirement in that plan. Scope
   "release_and_derivatives" covers the release and the exact derivative entries
   shown to the owner. Every decision is tied to one immutable intent.
4. Save decision_ref with the intent and request. To recover after a restart or
   lost response, repeat the exact record call or use get_project_owner_decision
   with project_id, release_root and request_id. An unchanged write returns the
   same ref and record even after project drift. That response is historical
   evidence. Live readiness comes from preflight. A changed instruction, scope
   or intent needs its own request ID and actual owner instruction. A rejection
   is retained as a distinct immutable record.

5. Call `publish_approved_set` in plan mode with `project_id`, `release_root`,
   the fields inside `publication` at the top level, and the returned
   `decision_ref`. Save and submit the returned `write_arguments` unchanged.
   Use one authorization form. For older callers, the separate inline
   `owner_approval` flow remains available.

The project publication write reopens the decision under the project and
release locks. The saved intent and receipt retain the exact approved plan.
The active manifest records the decision ref and caller-attested instruction.
Repeat the exact saved write after interruption or loss of the response. See
the [publication and recovery examples](publish_approved_set.md#publish-with-a-pinned-project-decision).
