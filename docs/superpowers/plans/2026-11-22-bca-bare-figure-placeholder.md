# Bare figure placeholder detection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Report isolated `[插图]` text placeholders for source-page review without deleting content.

**Architecture:** Extend the existing `pseudo_text` candidate scanner only. No new tool, write permission, matching rule for deletion, footnote binding, or structure rebuilding.

**Tech Stack:** Python, existing `bca.scan_tools`, `unittest`, actual VLM books.

**Spec:** `docs/BCA-研发闭环.md` and the two real source-page cases `plain/math` block 3697 and `plain/foucault` block 314; both are exact `[插图]` text blocks with no corresponding image on the source page.

## Global Constraints

- Failure is always no action: candidate only, `medium` confidence, original-page evidence required before any existing removal workflow.
- Match only exact `[插图]`, `type=text`, `source_label=text`, and no image block on the same page. Sentences, footnotes, other labels, or any same-page image block are negatives.
- Do not bypass the default `min_len=6` accidentally for other short strings; the exact marker is the only short-string exception.
- Original PDFs, Stage1, and baselines stay byte-identical. No GUI, release, new provider, new architecture, or subagent.
- Ruling: use existing `popo_remove` only after BCA actually reads the source page. If no default product improves, record detection-only and stop rather than claim conversion benefit.

## Review Focus

- Exact positive: two source-shaped blocks produce `bare_figure_placeholder` with medium confidence and no writes.
- Negative: a same-page image block, a non-text role, wrong `source_label`, or a sentence mentioning `[插图]` must not match.
- Short input: exact marker is allowed despite default `min_len=6`; other short strings still follow the existing threshold.
- Real evidence: current Math and Foucault placeholders are reported; old negative books do not gain new false candidates.
- Default effect: a fresh default run and independent readonly review must decide any actual disposition. Candidate count alone is not conversion benefit.

---

### Task 1: Narrow candidate with positive and negative tests

**Files:**
- Modify: `bca/scan_tools.py` (`_pseudo_text_impl`, `_pseudo_confidence`, `_pseudo_detail`)
- Test: `tests/test_bca_pseudo_text.py`

**Interfaces:**
- Consumes: existing `readability_scan(checks=["pseudo_text"])` candidate shape and `source_label` fields.
- Produces: additional `bare_figure_placeholder` candidates; all existing kinds, counts, and source bytes unchanged otherwise.

- [x] **Step 1: Add failing positive and negative tests**

Add a real-source-shaped test for Math id 3697 and Foucault id 314, expecting two `bare_figure_placeholder` candidates with `confidence=medium` and unchanged source SHA. Add a same-page image, wrong role, and sentence negative.

- [x] **Step 2: Run test to verify it fails**

Run: `.venv/Scripts/python.exe tests/test_bca_pseudo_text.py`
Expected: the new positive assertion fails because exact placeholders are not currently candidates; negatives pass.

- [x] **Step 3: Implement the narrow candidate**

Recognize only the exact marker and required source role. Allow this exact marker past the short-string threshold only; keep existing behavior for every other block. Report the marker and same-page image count in evidence. Return medium confidence and an original-page-review detail.

- [x] **Step 4: Run focused and mandatory verification**

Run the new test, `tests/test_bca_pseudo_text.py`, and the eleven mandatory suites in `AGENTS.md`. All must exit 0. Preserve any RED output and do not remove failing history.

- [x] **Step 5: Verify real books and default outcome**

Run the scanner on Math and Foucault, confirming their exact placeholders and unchanged source SHA. Use existing cached books for negative comparison, QC, and actual three-format review. Only then run a fresh default BCA and independent readonly audit if the candidate can produce a real improvement; otherwise record detection-only and stop.

## Execution result

Detection-only: both default products retain their placeholders, so no additional default run was used to manufacture a conversion-benefit claim. The two real positives and five design-time negative books retain their source bytes. Final focused tests: 43 passed; eleven mandatory files: 462 passed. Three cached pipeline runs exited 0 with QC 0/0/1, all missing_real=0, nav 10/96/40 and chapter starts read; the third book's existing front-matter overlap remains. See `.superpowers/sdd/2026-11-22-bca-bare-figure-placeholder/progress.md` and `_regress/holdout-next/math-foucault-verification.json`. Foucault's default remains blocked by two supplier 400 Content Exists Risk turns; fresh readonly completion does not replace it.
