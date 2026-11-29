Personal bench candidate; review before evaluating models.

Harbor 1.4 is the current format; legacy Terminal-Bench files are also included.
The image contains only the base snapshot, never solution or tests.
Run `python3 validate.py` for local empty/oracle checks (executes repository code).
Docker is optional; local checks do not prove container dependency completeness.

Verifier uses exact changed-file outcomes, so alternative correct implementations may fail.
Corrections are retained only in tests/hidden_requirements.json for manual verifier review;
prose requirements are not automatically executable assertions. Matched successful plain test commands are replayed without a shell.
The generic Python/git image may need project-specific pinned dependencies.
