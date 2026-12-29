# Initial release draft record

Date: 29 December 2026.

Contents: data files for recommendations and actions, reforms, cases, recoveries and reviews; the static-site builder; the checks; and the tests.

Data as at 29 December 2026. Status of the 60 actions is taken from Annexure A of the July 2025 progress report (as at 31 March 2025), with later developments noted where an official statement gives them.

Court-review results that have not been checked against the judgment are marked unverified.

The privacy page carries the shared privacy section for the Watch sites, directly under the heading, followed by the section about this site. The committed copy is pinned by SHA-256 `53ed3da8555d18ea0f6153fb1f8546fcf74399561517f2995045c2c502a0896b`.

Every page carries one visitor-counter image for its own path. No view count is shown.

Pull requests to `main` run a read-only check that builds the draft site and runs the checks and tests.

## Update of 29 December 2026

Full copies of the official source texts were removed from this repository. The checks now use minimal extracts containing the amounts and quotations that appear in the data, and every extract is checked for private names. Source links are unchanged.

Additional repository protection: main cannot be force-pushed or deleted, pull requests to main require the check pr-check / build-and-test, administrators can bypass these rules only through pull requests, workflow runs from all external contributors require approval, and the default workflow token is read-only.
