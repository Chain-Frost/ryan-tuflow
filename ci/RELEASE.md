# Specialist wheel publication

A successful main push CI run can publish the exact wheel that passed its
installed-wheel matrix. Publication requires the current main commit to be
the recorded merge commit of a pull request to this repository's main branch.
Adding the `skip-release` label or including `[skip release]` or
`[skip-release]` in the merge commit message suppresses automatic publication.

The main package job uses the shared Ryan Tools allocator at the revision
selected in the build workflow. It stamps the build checkout with `YY.M.D.N`
using the Perth date at build time. The first revision each day is 1. On the
transition day, allocation advances past the source, every PyPI version
(including legacy CI run numbers) and calendar tags. A tagged commit reuses
its version. The commit time still supplies the reproducible build epoch.
Run `python -m ci.check_calendar` with the workflow's sparse checkout in
`.release-tools` to check the allocator and the Perth date boundary.

The publisher restores the tested version from the digest-verified single
wheel before checking its internal metadata. It never reallocates at upload.
A separate job checks the PyPI filename and SHA-256 before creating a
lightweight `vYY.M.D.N` tag at the tested SHA. It never moves a tag.
If tagging fails, rerun the failed tag job. An identical current release
can also recover its tag on publisher retry without another upload.

The existing publisher and PyPI Trusted Publishing environment handle both
automatic and manual publication. Automatic publication requires a
run-scoped CI artifact and validates its GitHub ZIP digest, wheel contents and
PyPI release history. It rechecks the CI attempt, main tip and merge eligibility
in the publishing job. A superseded candidate or an identical published wheel
is skipped. A different wheel at the same published version fails validation.

Manual dispatch remains available on main using the CI run ID and attempt,
artifact ID, approved commit and approved wheel SHA-256. Repository approval
variables must contain the same commit and wheel digest. A manual release can
use the older artifact naming format when the candidate is still the main tip.
