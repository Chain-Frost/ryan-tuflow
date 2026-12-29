# Specialist wheel publication

A successful main push CI run can publish the exact wheel that passed its
installed-wheel matrix. Publication requires the current main commit to be
the recorded merge commit of a pull request to this repository's main branch.
Adding the `skip-release` label or including `[skip release]` or
`[skip-release]` in the merge commit message suppresses automatic publication.

The main CI package job stamps `YY.M.D.RUN` into its local `pyproject.toml`
before building. The date comes from the commit timestamp in UTC and `RUN`
is the CI workflow run number. The publisher derives the same version from
the source commit and CI run, and neither workflow commits the change. Failed
job reruns reuse the build artifact from their run. A complete rerun replaces
that run's artifact.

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
