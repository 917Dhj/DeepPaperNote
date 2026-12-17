# Changelog

This file tracks notable **release-level** changes to DeepPaperNote.

It is not intended to record every small edit, wording tweak, or internal refactor.
Add an entry here when the project meaningfully changes for users, for example:

- a new capability is added
- a new workflow becomes officially supported
- a new integration or interface is introduced
- a release changes how users install, run, or rely on the skill

## Unreleased

## v3.1.0

DeepPaperNote runs substantially faster on large Obsidian vaults and long papers—with pure Python optimizations and zero extra dependencies—and adds official plugin support for Google Antigravity.

### Added

- **Antigravity plugin support.** Added `.antigravity-plugin/plugin.json` and the project logo so all four skills (`deeppapernote`, `paper-glossary`, `research-memory`, and `organize-wiki`) install cleanly as a plugin on Google Antigravity alongside Claude Code and Codex.

### Improved

- **End-to-end pipeline performance (4.4× faster).** In benchmark runs on a 30-page paper against a 400-note vault with 150 glossary terms, the 6-stage preparation pipeline dropped from 20.1s to 4.6s with identical note semantics and pixel-identical 300-DPI figures.
- **Obsidian vault scaling.** Vault connection scanning dropped from ~9.6s to ~65ms on a 400-note vault (>140× faster), glossary term lookup is ~19× faster, and Formal Save is ~2.6× faster with single-lock vault scanning and deduplicated PDF hashing.
- **PDF and figure extraction (~50–60% faster).** Full-document caption anchors are now extracted once in `extract_source_text.py` and reused by `extract_pdf_assets.py` (verified against the actual PDF SHA-256 on disk, with full-document fallback for standalone runs), preserving >40-page cross-page caption disambiguation. Per-page layout caching, single-render 96-DPI crops, and `PIL.ImageDraw` temporary review grids (with MuPDF fallback) reduce extraction overhead while keeping final 300-DPI archived figures pixel-identical.
- **Online metadata lookup (~3–4× faster).** Crossref, OpenAlex, Semantic Scholar, and arXiv are now queried concurrently across distinct hosts while staying serialized per host and merging observations in deterministic order, with cached TLS contexts.
- **Linting, startup, and environment checks.** Lazy-loading PyMuPDF removes ~60ms from non-PDF CLI invocations, long-note linting is 2.3× faster (6.4× on compute), equation extraction avoids regex backtracking, and `check_environment.py` caps directory scanning to depth 3 (~76× faster).
- **Companion skills scaling.** On 500-paper libraries, `organize-wiki` preview is ~7.8× faster and library scanning 3.3× faster; `paper-glossary` proposal generation is ~12× faster and article linking 5.3× faster with byte-identical `proposal_sha256`; `research-memory` reading aggregation is ~2.1× faster.

## v3.0.0

DeepPaperNote now reads each paper by its type, and every note joins your vault.

### Added

- **Reading by paper type.** Each paper is read as one of ten types: method, system, theory, position, benchmark or dataset, discovery empirical, human-subjects empirical, survey or review, qualitative empirical, and humanities argument. The type decides the note's middle sections, the core questions it must answer, and its workflow table. The questions draw on reviewer guidelines and reporting standards such as those of NeurIPS, ICLR, ACL, CONSORT, and PRISMA.
- **Takeaways** follows Limitations, with Transferable Ideas and Next Steps.
- **My Notes** now belongs to you: a new note holds only a guidance line, and regenerating the note keeps whatever you wrote there.
- **Connections** replaces References. It links the note to related paper notes already in your vault, whether the paper cites them or not, and lists the key prior work instead of copying the bibliography.
- **Structured frontmatter** on every note (`paper_type`, `methods`, `datasets`, `tasks`, `read_date`, and more). The keys stay in English in both languages, so one Obsidian Bases view can query every note.
- `research-memory` is a new companion skill that keeps a note of your research directions. DeepPaperNote reads it to tailor each note's Takeaways to your research.
- `organize-wiki` is a new companion skill that organizes the paper library with you. It agrees on the domain folders and writes them as `<Vault>/DeepPaperNote/domains.md`. After you confirm a preview, it moves misfiled paper folders, fixes `papers/` tags, and rewrites path links. Every reorganization is logged and the last one can be undone.
- DeepPaperNote can now be installed as a Claude Code plugin from the repository's own marketplace, with `claude plugin marketplace add 917Dhj/DeepPaperNote`. The skills CLI (`npx skills add`) remains the agent-neutral route.
- **Visual Review.** Every figure and table candidate is reviewed visually before it enters the note, and one that does not hold up is left out with a recorded reason.
- `run_state.py status` reports a run's progress, missing artifacts, and next step, without changing anything.

### Changed

- Notes are written as one story for a reader from an adjacent field, and the final review checks that story along with the answers to the core questions.
- The final quality review is now a required gate: Formal Save refuses a note that has not passed it.
- The agent now chooses each new paper's domain folder after reading what the existing domains hold, or the user's convention in `<Vault>/DeepPaperNote/domains.md`. It reuses an existing domain by default and creates a new one only with a stated reason, which the final report repeats. The keyword table `domain_rules.yaml` is removed.
- A saved note carries exactly one `papers/<domain>` tag, and it must name the folder the note is saved in.
- Images saved in the vault are named after their label in the paper, such as `figure_1.png`.
- When a glossary library shares the vault, DeepPaperNote suggests running `paper-glossary` on the paper after saving.
- Regenerating a note replaces a re-cropped image of the same name instead of refusing the save.

### Fixed

- Figure and table extraction, now checked against a 34-paper regression corpus: captions are read from the page layout; crops stay in their column and keep every table row; bilingual table captions and figures printed under their caption crop correctly; footnote marks no longer end up in captions.
- Title detection no longer mistakes a journal header or a split subtitle for the title, and keeps lead-ins such as `Position:`.
- A PDF whose text cannot be read now stops the run instead of producing a note.
- Script output no longer fails on Windows consoles with encodings such as cp1252.
- `paper-glossary` now links terms written in backticks.
- The Chinese style check no longer counts formulas and backticked names.

### Upgrade notes

- Notes saved by earlier versions keep their old structure until you regenerate them. When a regenerated note keeps an old 我的笔记 section, the save report says it may hold text the model wrote, so you can check it.
- `domain_rules.yaml` is removed. To shape how papers are filed, use `organize-wiki`, which writes `<Vault>/DeepPaperNote/domains.md`.

### Internal

- The pipeline runs in separate acquire and prepare phases, `common.py` is split by responsibility, and CI runs ruff and the parallel test suite on Linux, macOS, and Windows.

### Documentation

- Rewrote both READMEs around what users get from DeepPaperNote.

## v2.3.1

### Improved

- Papers collected with DeepPaperNote Connector can now be read and saved as notes in the same Obsidian paper directory.
- DeepPaperNote can reuse PDFs already in the Vault and follow an explicitly requested arXiv version, reducing repeated downloads.
- Different PDF versions of one paper can have separate notes and figures in the same directory, while existing notes, filenames, and links are preserved.
- When it is unclear which paper directory or PDF to use, DeepPaperNote asks the user to choose.

### Fixed

- Fixed reading and saving archived PDFs with newer PyMuPDF releases.

### Documentation

- Added a dedicated DeepPaperNote Connector introduction and installation link to the English and Chinese READMEs.
- Refreshed the README illustration and added installation guidance for uv users.

## v2.3.0

### Added

- Added end-to-end English output through User Configuration or `--language en`, including localized note schemas, paper-type planning contracts, figure callouts, grounding, final-note linting, and Formal Save validation.
- Added one device-local `config.json` for language and save preferences, with first-use/repair inspection, confirmed migration, atomic persistence, and run-scoped overrides.
- Added Vault-wide Save Target Admission backed by the original PDF SHA-256 and a hidden paper-directory sidecar, so source-identical language variants share one directory and same-language overwrites require explicit hash-bound confirmation.

### Changed

- Complete valid Run Overrides now satisfy Configuration Readiness without reading `~/.deeppapernote/config.json`; incomplete overrides continue through the existing User Configuration fallback and validation flow.
- Obsidian notes now use language-specific filenames, and Windows sidecars receive the native Hidden file attribute in addition to their dot-prefixed name.
- Successful runs now report the saved note path and domain, validation results, figure and table counts, warning count, and final note integrity check.

### Fixed

- Formal Save now preserves LF line endings on Windows instead of applying platform-specific newline conversion.

### Contributors

- Added configurable English note output from [PR #26](https://github.com/917Dhj/DeepPaperNote/pull/26) by [@basbun](https://github.com/basbun).

## v2.2.0

### Improved

- Figures and tables are now cropped to the scientific visual body, keeping axes, legends, panel labels, table headers, and other internal labels while excluding external captions and surrounding paper prose.
- Selected visual assets are rendered at 300 dpi and reviewed with full-page context before insertion, improving readability and reducing incomplete or mismatched crops.
- Recoverable crop-boundary problems can receive one bounded correction and a fresh review instead of immediately losing an otherwise useful figure or table.

### Fixed

- Unreviewed, incomplete, malformed, or outdated visual approvals now fail closed instead of allowing an unreliable image into the final note.
- Formal Save now verifies that the image copied into the paper-local `images/` folder is exactly the asset that passed visual review.

## v2.1.1

### Added

- Added a built-in, read-only Zotero Local API integration with local attachment discovery, explicit `auto` / `off` / `required` resolution policies, and environment diagnostics.

### Fixed

- Enforced a canonical paper-identity boundary across metadata collection, PDF acquisition, evidence extraction, and synthesis so conflicting or ambiguous identities fail closed.

### Contributors

- Added the Zotero Local API integration from PR #13 by [@KumamuKuma](https://github.com/KumamuKuma).

## v2.1.0

### Added

- Added `paper-glossary` as an optional companion skill. It builds reusable Obsidian terminology notes from saved DeepPaperNote source artifacts, previews a reviewed shortlist before writing, and can link selected terms back to an explicitly supplied paper note.
- Added a canonical single-paper Source Corpus so downstream reading stages use the complete validated raw text and source manifest instead of relying on truncated candidate chunks.
- Added explicit paper-identity verification and bounded repair before PDF acquisition. Ambiguous or mismatched identities now fail closed instead of silently continuing with the wrong paper.
- Added a reproducible note-quality regression workflow, evaluator prompt, and rubric under `evals/` for contributor validation.

### Changed

- Converted the repository to a dual-stack Claude Code and Codex plugin layout with the canonical skill under `skills/deeppapernote/`.
- Simplified installation guidance to the interactive repository command `npx skills add 917Dhj/DeepPaperNote`, which lets users choose skills and target agents.
- Reused acquisition artifacts across pipeline stages to avoid repeating successful paper resolution, metadata, and PDF work.
- Formalized Obsidian save behavior: workspace output requires explicit user choice, failed vault saves no longer switch destinations silently, and final note and image paths must stay inside the authorized save target.
- Aligned figure and table decisions with the generated writing contract so planned insertions and retained placeholders remain consistent through final save.

### Fixed

- Improved PDF acquisition failures and lint feedback so blocked stages report actionable causes instead of producing incomplete-looking success states.
- Fixed Windows-style Obsidian subdirectories so `Research/Papers` is not duplicated in saved note paths.
- Cross-platform (Windows) path and encoding robustness: read files with `utf-8-sig` so a UTF-8 BOM (as written by PowerShell/Notepad) no longer crashes JSON loading or corrupts saved notes; tolerate CRLF line endings in note linting; and compare/emit paths without assuming `/` so the vault folder and Markdown image links resolve correctly on Windows. No behavior change on Linux/macOS.
- Rejected Windows-rooted workspace output paths that could escape the configured workspace save boundary on non-Windows hosts.
- Hardened glossary selection, link-stem handling, and confidence validation so invalid or stale glossary artifacts fail before modifying Obsidian notes.

### Contributors

- Added the `paper-glossary` companion skill and its selection workflow from PRs #8 and #11 by jiang4wqy.
- Incorporated the paper-fetching and lint-feedback improvements from PR #3 by Zebang Cheng.
- Incorporated the Windows Obsidian path normalization fix from PR #4 by KumamuKuma.
- Incorporated the Windows path/encoding robustness fix from PR #5 by jiang4wqy.

## v2.0.0

- Strengthened note-depth planning with source-grounded central claims, claim boundaries, limiting-result coverage, mechanism-to-result mapping, comparative positioning, reusable takeaways, follow-up questions, and a separate final analytical quality review before readability polish.
- Expanded benchmark/dataset and clinical paper guidance to cover sample statistics, data access, privacy constraints, and reproducibility boundaries when the paper reports them.

## v1.1.1

Small patch release that fixes existing logic gaps.

### Fixed

- Tightened final-note linting so retained figure/table placeholders must use the standard `[!figure]` callout format.
- Strengthened table crop quality checks so crops contaminated by running prose or other figure/table captions fail closed.

### Notes

- This remains a stable release.
- The release asset continues to ship as a clean manually installable `DeepPaperNote.zip`.

## v1.1.0

Minor stable release with a major figure/table extraction quality upgrade.

### Added

- Added figure-level PDF asset extraction that renders caption-anchored page regions instead of relying only on raw xref image objects.
- Added richer `figure_assets` metadata for extracted figures and tables, including labels, captions, extraction kind, and visual quality signals.
- Added visual quality gates so weak crops can fail closed and remain placeholders instead of being treated as insertion-ready images.
- Added `figure_assets` to the synthesis bundle so model-side review can inspect richer figure/table candidates.
- Added regression tests for figure asset candidates, placeholder-first planning, label normalization, and visual quality rejection.

### Changed

- Improved extraction for complete figures, vector-heavy papers, fragmented LaTeX tables, and caption-on-bottom tables.
- Preserved DeepPaperNote's placeholder-first behavior: extracted figure assets are exposed as candidates, not automatic note insertions.
- Strengthened figure-placement and final-writing guidance around visual quality review and candidate handling.

### Contributors

- Incorporated the figure-level extraction work from PR #1 by KuangjuX, with follow-up changes to keep insertion semantics placeholder-first.

### Notes

- This remains a stable release.
- The release asset continues to ship as a clean manually installable `DeepPaperNote.zip`.

## v1.0.1

Patch release after `v1.0.0`.

### Changed

- Added YAML frontmatter and wikilink rules for Obsidian-native features.
- Fixed `lint_note.py` compatibility with YAML frontmatter.
- Added tests for frontmatter stripping and frontmatter-aware lint compatibility.
- Fixed wikilink target resolution with a lookup-first, fail-closed approach.
- Removed unused image assets that were no longer referenced by the README files.

### Notes

- This remains a stable release.
- The release asset continues to ship as a clean manually installable `DeepPaperNote.zip`.

## v1.0.0

First stable release of DeepPaperNote.

### Changed

- Reframed DeepPaperNote as a pure cross-agent skill for Claude Code, Codex, Cursor, Copilot, Gemini CLI, and other Agent Skills-compatible environments.
- Kept the root `SKILL.md` as the single canonical skill entrypoint.
- Updated installation guidance for `npx skills add 917Dhj/DeepPaperNote -a codex` and `npx skills add 917Dhj/DeepPaperNote -a claude-code`.
- Removed experimental onboarding/setup pseudo-surfaces and the temporary Claude plugin wrapper structure.
- Added `AGENTS.md` and `CLAUDE.md` for repo-level agent guidance.
- Added explicit Python `>=3.10` interpreter guidance for agents running bundled scripts.

### Preserved

- The evidence-first deep-reading pipeline.
- Obsidian-first output behavior.
- Figure/table placeholder-first policy.
- Lint gate and final readability review.

## v0.3.2-alpha

Fifth public alpha release of DeepPaperNote.

### Changed

- Strengthened `local_pdf -> enrich_metadata` so Zotero-style attachment filenames no longer dominate metadata resolution.
- Added local PDF metadata hints that prefer embedded PDF title, DOI, arXiv identifiers, and first-page title signals before falling back to cleaned filenames.
- Added local-PDF-only title correction so high-confidence external matches can replace noisy attachment-style titles without changing the global merge policy.
- Tightened candidate scoring so published venue/DOI records are preferred over preprint-style matches when both are available.
- Normalized common PDF ligatures such as `ﬁ` and `ﬂ` during text extraction so titles and other extracted strings are cleaner and more stable.

### Packaging

- Rebuilt the release zip from the latest `main` branch state for `v0.3.2-alpha`.

### Notes

- This is still an alpha release.
- Chinese remains the only fully supported output language.
- Figure replacement is still conservative and placeholder-first when image confidence is insufficient.

## v0.3.1-alpha

Fourth public alpha release of DeepPaperNote.

### Changed

- Changed the default Obsidian paper root from `20_Research/Papers` to `Research/Papers`.
- Aligned runtime path resolution, save behavior, and tests with the new default paper root so new notes land in the updated location consistently.

### Packaging

- Rebuilt the release zip from the latest `main` branch state for `v0.3.1-alpha`.

### Notes

- This is still an alpha release.
- Chinese remains the only fully supported output language.
- Figure replacement is still conservative and placeholder-first when image confidence is insufficient.

## v0.3.0-alpha

Third public alpha release of DeepPaperNote.

### Changed

- Added a dedicated `创新点` section near the front of the note and strengthened the front-matter contract.
- Added explicit `### 机制流程` guidance for method and system papers so the execution chain is reconstructed more clearly.
- Strengthened ablation handling so notes are more likely to capture failed settings, weaker variants, and trade-offs rather than only best-case results.
- Renamed the opening abstract block to `原文摘要翻译` and tightened the contract so it is treated as a Chinese translation of the original abstract rather than a newly written summary.
- Tightened the `核心信息` block into a fixed metadata zone and explicitly forbade analysis or judgment from leaking into it.
- Added a required `final_readability_review` stage after script lint to improve fluency, remove stiff phrasing, and reduce unnecessary English leftovers.
- Added a dedicated math syntax gate to catch common Obsidian / MathJax rendering failures before final save.
- Strengthened the overall workflow contract so the model is less likely to silently skip required stages, downgrade output behavior, or claim completion too early.
- Tightened Obsidian save rules and fixed the duplicated paper-slug directory bug during note writing.

### Packaging

- Added a release zip asset for v0.3.0-alpha and narrowed the release package to omit README files, license/changelog docs, and showcase media.

### Notes

- This is still an alpha release.
- Chinese remains the only fully supported output language.
- Figure replacement is still conservative and placeholder-first when image confidence is insufficient.

## v0.2.0-alpha

Second public alpha release of DeepPaperNote.

### Changed

- Strengthened the note-writing contract so technical papers are pushed closer to replication-oriented reading notes rather than polished summary rewrites.
- Added explicit short note planning before final note generation.
- Added equation-aware output guidance so key formulas can be preserved in LaTeX when they are central to understanding the method.
- Added stricter final self-review requirements for key numbers, method explanation depth, and technical completeness.
- Added stronger formatting checks for suspicious mid-sentence line breaks and math accidentally rendered as code.
- Updated the abstract section contract to keep both the original abstract and a Chinese translation.
- Made the Chinese README the default GitHub homepage and clarified that Chinese is currently the only fully supported note language.

### Documentation

- Split the English README into `README.en.md` while keeping the Chinese README as the default repository homepage.
- Updated homepage messaging to better emphasize replication-oriented technical note quality.

### Notes

- This is still an alpha release.
- Chinese remains the only fully supported output language at this stage.
- High-confidence figure replacement remains conservative; placeholder-first behavior is still preferred when image certainty is low.

## v0.1.0-alpha

First public alpha release of DeepPaperNote.

### Added

- Initial public Codex skill workflow for generating a deep-reading note from one paper.
- Model-facing synthesis bundle pipeline with deterministic evidence gathering.
- Placeholder-first figure planning and Obsidian folder-per-paper output structure.
- Zotero-first helper workflow for local-library-first paper resolution.
- Workspace fallback output when no Obsidian vault is configured.
- OCR fallback for low-text PDF pages.
- Domain-aware note routing that prefers existing vault domains before creating new ones.
- Minimal automated test suite and GitHub Actions CI.
- Setup-assistant entry points such as `/deeppapernote doctor` and `/deeppapernote start`.

### Documentation

- Bilingual project README (`README.md` and `README.zh-CN.md`).
- MIT license and initial project metadata via `pyproject.toml`.

### Changed

- Standardized figure placeholders to a stable callout format.
- Shifted the architecture toward model-first paper understanding.
- Moved image output into paper-local `images/` folders.

### Notes

- This is an alpha release.
- Figure replacement quality still depends on extraction quality and semantic matching confidence.
- Some environments may expose different `python3` interpreters across sessions; doctor now reports the active interpreter explicitly.
