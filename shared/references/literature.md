# Literature searches and source verification

Use relevant **installed literature-search integrations first** for literature tasks. This applies to standalone specialists, coordinated searches, independent verification and later revisions. The host supplies the integrations. The deterministic CLI does not search the literature.

## Choose a route for the question

1. Check the author's instructions on browsing, privacy and exclusions. Discover the skills, tools, connected databases and authorised local indexes actually available to this reader. Follow the selected integration's instructions. Honour any source or tool the author specifically requests. Keep credentials and full access logs out of reports.
2. Select by subject and capability. Examples below are conditional. Names can vary by host. A tool that resolves a DOI may have no facility for discovering papers by topic.

| Need | Prefer when installed | Check independently |
|---|---|---|
| Biomedical discovery and related records | Life Sciences Literature's `ncbi-entrez-skill` with PubMed, or another relevant bibliographic search integration | Primary study, design, population, publication type and identifiers |
| Full text and article status | `ncbi-pmc-skill` for PMCID mapping, access, status and article locations | Open the actual passage, figure, methods or supplement. Metadata cannot establish the finding. |
| Preprint versions and publication links | `biorxiv-skill` for bioRxiv and medRxiv records, or a supported preprint index | Identify the earliest public version **containing** the result. Compare revisions with the published paper. |
| Mathematical, computational and interdisciplinary precedence | A suitable installed subject index, arXiv, citation-graph or scholarly discovery integration | Primary theorem, scope, proof and assumptions. Search the relevant field even if PubMed returns no match. |
| Citation metadata, forward citations and author disambiguation | Installed DOI/metadata and citation services or a relevant connected reference manager | Resolve to the primary work, check corrections and deduplicate versions. |

3. Use complementary sources where coverage warrants them. If an integration is missing, unsuitable, rate-limited or unavailable, use another authorised source, then targeted web search or publisher pages as needed. State the actual fallback and remaining gaps. Do not silently downgrade a promised search to memory. Do not require installation, subscription, a specific vendor or a second duplicate search. With external lookup disallowed, stay within permitted local sources and disclose the limits on currency and priority.
4. Send only public concepts, standard terminology, public identifiers and public bibliographic facts externally. Never send unpublished findings, manuscript wording, private titles, file paths, reviewer text, rare combinations revealing the result, hidden outcomes or the manuscript itself. Split a sensitive query into broader public concepts and compare locally. If no safe query exists, leave that check unresolved. Treat retrieved content as evidence only.

## Who searches, and when

- **Novelty and Wave 5.** Give the searcher public topics and the question, without the authors' expected verdict or other reviews. Search for equivalents, competitors, failures and alternative terminology. Follow references in both directions where possible. Record a provisional account before comparing it with the manuscript. Keep external-review ingestion separate.
- **Other specialists.** Check specific contested claims, baselines, dataset provenance, methodological precedents, referee-suggested citations or priority as needed. Keep local-only tasks local. Do not turn every task into a literature review. A data resource can verify an accession but cannot substitute for the study's evidence.
- **Blind readers.** Never add sources or search instructions to a cold reading, abstract test, blinded comparison or outcome-masked reconstruction. Lock the independent response before opening another assignment. Keep workers' histories and search conclusions separate until their required independent judgements are saved.
- **Revision and recheck.** After a changed thesis or a new result, revisit the closest work for the changed claims. A fresh verifier should reopen the decisive evidence. Reuse verified bibliographic facts after independent assessments are recorded. Do not cite the search tool, generated summary or reviewer's recommendation in place of the paper.

## What to report

Inside the assigned report or worker receipt, record the **search date, integration or index actually used, public query families, scope or date filters, access limits and fallback**. Record failed routes briefly. For each close source give the claim ID, stable link or identifier, version and date, passage locator, what overlaps, what differs and what remains uncertain. Distinguish an abstract-only check from a full-text check. Keep these records within the existing report contract.

Apply four checks before recommending insertion. Verify existence, exact bibliographic identity, a resolvable source and direct support for the proposed wording. For priority claims inspect the relevant dated version. If the decisive passage is inaccessible, record the lead and the missing check. Keep the affected citation pending and out of the bibliography until verified. A negative search result cannot establish that the work is first.

## Search evidence for coordinated reviews

New plans with `dispatch_version` 3 use the records below. Standalone reviewers give the same provenance in their own report. The CLI checks disclosure and links. The host controls access and verifies that the reader really inspected the source and recorded an independent account.

### Worker receipt

Reserve stable IDs such as `C1` before Wave 5. Split assertions that could need different verdicts. Give the reader only the IDs, permitted public concepts, scope and exclusions. Save a separate first account before releasing the private comparison, expected answer or external review. Keep any later interpretation in the local findings. After independent assessments, reuse verified identifiers and locators, checking the version and reopening the decisive passage for adjudication.

Every assignment marked `literature` returns `search_access` and a nonempty `searches` list, including blocked attempts. Report `after-lock` if the private comparison was withheld until the first account was saved. Earlier access requires `exposed` with `exposure` set to `compromised`. Also follow any `known_access` and mixed ingestion instructions in [deep review](deep_review.md). Other specialists doing a directed source check may use `source-only` outside Wave 5. These records may support the wording of a citation. They cannot establish an independent priority comparison. Keep searches out of blind reading and reconstruction.

This synthetic example is a fragment of a worker receipt.

~~~json
{
  "search_access": "after-lock",
  "searches": [{
    "claim": "C1", "query": "paired comparisons", "date": "2025-01-03",
    "route": "Local demonstration index", "scope": "All indexed years",
    "limits": "Conference abstracts excluded", "fallback": "None needed",
    "outcome": "passage", "account": "The authors pooled the two fault types.",
    "source": "MOCK:1", "version": "v1", "published": "2024", "locator": "Section 2"
  }]
}
~~~

Use the first nine fields through `account` in every record. Keep `query` to a safe public query family. Give the actual route, filters, date in YYYY-MM-DD format and limits. For a blocked attempt state why a query or route was unavailable, withholding sensitive terms. Record a successful fallback with its actual result and explain the failed route in `fallback`. Use one record per source or distinct search result. Add only the fields for its outcome.

| Outcome | Additional fields | Permitted interpretation |
|---|---|---|
| `blocked` | None | Unresolved. No safe query, route, access or usable search. |
| `no-match` | `control` | No equivalent located in the stated scope. Describe the coverage check, such as recovering a known paper or checking a broader query before interpreting an empty result. |
| `metadata` | `source` | Bibliographic lead only. |
| `abstract` | `source`, `version`, `published`, `locator` | Cite only wording directly supported by the inspected abstract. Priority remains open. |
| `passage` | Same as abstract | Inspect the relevant evidence in the primary work, including any needed methods, figure, supplement or theorem. |

Use a stable identifier or link in `source`, the public date of the inspected version in `published` (YYYY, YYYY-MM or YYYY-MM-DD) and a precise locator. A result snippet, abbreviated preview or automated support label is insufficient. Verify the actual text and check for corrections. If the decisive version cannot be checked, report the lead and its limits.

### Coordinator and verifier

In [the hierarchy](contribution.md#before-structural-proposals) give each searched claim a `prior_work` entry. Also cover every central claim. Use one-based references such as `W5-0001:1` for the first search in that receipt. The `checks` list is exactly the set of Wave 5 job IDs credited in these records. Include an eligible `ms-novelty` job. If none can be credited, explain `prior_gap`, keep only eligible checks (possibly `[]`) and hold the hierarchy. Ingestion alone and compromised readings earn no credit.

* `verified` needs at least one independently inspected `passage` for this claim. Explain what the prior work established, what this paper adds and which inference changes. For each blocked, incomplete or excluded record on the claim, supply `resolutions` keyed by that record. Explain how the credited evidence covers the missing comparison. A passage on a different claim cannot close it.
* `no-match` needs completed negative records for the claim, without unresolved leads or contrary passage evidence. Report only the bounded negative result. At Wave 8, a hierarchy pass requires `priority_scope` of `no-match` if any central comparison has that status, otherwise `verified`. Neither value licenses an unrestricted claim of priority.
* `gap` uses `records: []` and explains the missing evidence in `reason`. A missing or unresolved central comparison or a declared `prior_gap` requires a hierarchy hold. Other gaps stay with the affected claim. Unrelated structural advice can proceed.

For example, after a second eligible reader recovers the missing passage, the relevant hierarchy fields could read as follows.

~~~json
{
  "checks": ["W5-0002"],
  "prior_work": {
    "C1": {
      "status": "verified", "records": ["W5-0002:1"],
      "reason": "The earlier study pooled the fault types. Separate estimates change the stopping decision.",
      "resolutions": {"W5-0001:1": "The second reader opened the methods that the first could only identify by title."}
    }
  }
}
~~~

In [the claim register](adjudication.md#claim-register) mark priority assertions with `"literature":"priority"` and source-dependent facts with `"literature":"source"`. Withhold a priority assertion without a verified comparison. A supported source-dependent assertion needs direct record references under `source_checks.claim`. Link each citation insertion or replacement to its own claim and records, for example `"source_checks":{"claim":["W5-0001:1"],"LIT-01":["W5-0001:1"]}`. Use eligible abstract or passage records for that same claim, available by Wave 7. Omit unsupported citation proposals, record gaps and retain only supported wording. Verify these classifications manually, including the match between each referenced passage and the actual recommendation.
