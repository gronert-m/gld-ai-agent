# Third-Party Code

This private source snapshot does not grant a blanket open-source license.
Obtain permission before redistributing code for which no license is recorded.

- The GLD tools under `vendor/gld` originate from `gronert-m/gld-ai-agent`,
  `gld-stable`, commit recorded in `vendor/gld/provenance.json`. No upstream
  license was included in the original vendoring snapshot. Verify redistribution
  rights before making this repository or its installer public.
- Lucide's license is in `static/lucide-LICENSE`.
- Chart.js, markdown-it, and DOMPurify notices are alongside their vendored files
  under `static/vendor`; versions/provenance are in its manifest.
- The installer bundles uv 0.13.7, copyright Astral Software Inc. uv is available
  under MIT or Apache-2.0; both license texts are included in the installer runtime.
- Python and Python/npm dependencies retain their respective licenses. Their
  versions and integrity hashes are locked, but their code is downloaded during
  installation rather than checked into this repository.
- Playwright MCP is obtained from the official npm package using
  `browser-runtime/package-lock.json`. Chrome, Node.js, Tesseract, and Poppler are
  not included. The Bank's internal `itsai` package is not included.
