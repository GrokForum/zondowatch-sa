# ZondoWatch SA (data and pipeline)

Data, checks and the static-site builder for ZondoWatch SA, a draft public record of what happened after the Judicial Commission of Inquiry into Allegations of State Capture (planned at zondowatch.grokforum.site).

Commission findings are not criminal convictions. Every entry carries a status label, the date the status was checked, and a link to the official source.

## Data

- `data/recommendations_actions.csv`: the 60 actions in the President's Response Plan, the legislative items in Annexure B, later aggregate status, and Parliament's count of its recommendations.
- `data/reforms.csv`: the legislative items in Annexure B of the July 2025 progress report.
- `data/cases.csv`: criminal matters, with a status for each named person.
- `data/recoveries.csv`: SIU and AFU recoveries, settlements, restraints and preservation orders, with amounts as printed in the source.
- `data/reviews.csv`: court reviews of the Commission report. Outcomes not checked against the judgment are marked unverified.
- `data/extracts/` and `data/sources_manifest.json`: the amounts and quotations taken from the official sources and used by the checks, pinned by SHA-256. The manifest also records each source's URL and the SHA-256 of the full source text. Full source texts are not stored in this repository.

## Checks

```sh
python3 pipeline/build_site.py
python3 pipeline/gates.py
python3 -m pytest -q
```

The build runs every gate and removes its output if any gate fails. The gates check privacy (including the source extracts), status labels, internal wording, source links and dates, Rand amounts against the pinned sources, quoted text, court-review results, and the draft guards (DRAFT banner, `noindex, nofollow`, `robots.txt` disallowing all crawling). `changes/` is kept in this repository and is not part of the site build.

The privacy page carries the shared privacy section for the Watch sites, copied byte for byte from `pipeline/watch-privacy-shared.html`, directly under the heading, followed by the section about this site. The gate checks that the committed copy matches the pinned SHA-256 `53ed3da8555d18ea0f6153fb1f8546fcf74399561517f2995045c2c502a0896b` and appears once, in that position.

Every page carries one visitor-counter image, `https://grokforum.goatcounter.com/count?p=/zondowatch<path>`, and the content security policy allows that host for images. No view count is shown.

Routine data updates that keep the same labels are checked by `pipeline/classify_change.py`. Updates that add a named person or company, change a label, or set a court-review result from a judgment are held for separate review.

Pull requests to `main` run `.github/workflows/pr-check.yml`, which builds the draft site and runs the checks and tests. It only reads the repository and never deploys.

Licences: code AGPL-3.0 (`LICENSE`); data and text CC BY-SA 4.0 (`LICENSE-DATA`).
