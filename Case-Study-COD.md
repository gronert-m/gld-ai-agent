## Use Case: AI-Assisted Harmonization of COD 2004 and COD 2012

### Why this case matters

This case was selected as a test of whether AI can add value in one of the most demanding parts of the GLD production process: the harmonization of a survey that is related to an existing survey family, but not sufficiently standardized or well documented to be treated as a routine year update. COD 2004 and COD 2012 presented that type of challenge. The two rounds came with different raw-file structures, uneven documentation quality, and important discrepancies between questionnaire flow, raw variables, and derived variables in the source data. As a result, the central challenge was not simply to code variables quickly, but to reconstruct a basis for the harmonization choices before finalizing the code.

This makes the case relevant for the GLD team. The binding constraint in harmonization is often not the production of a first draft of code, but the broader onboarding burden: understanding the survey architecture, identifying the relevant source files, tracing how concepts are implemented in the raw data, testing what is and is not defensible, and documenting decisions clearly enough that future rounds do not require the same effort to be repeated. That is precisely the margin on which AI assistance would need to prove its value if it is to be integrated meaningfully into the GLD workflow. 

### Starting point

The available materials included raw Stata files, questionnaires, manuals, and technical reports. Even so, the starting point remained operationally incomplete. The relevant Phase 1 employment content had to be identified from within a broader 1-2-3 survey architecture; documentation was fragmented across multiple reports; several important concepts were clearer in the questionnaire than in the delivered microdata; and some derived variables in the raw files raised additional interpretation questions rather than resolving them. In practical terms, this meant that the work could not begin as a standard carry-forward harmonization. It had to begin as a survey-onboarding exercise.

This distinction is important. A routine survey-series update mainly tests coding efficiency. A novel-survey onboarding case tests something more fundamental: whether AI can help reduce the initial burden of understanding what the survey is, what part of it matters for GLD, and what can be supported methodologically. 

### How the work was organized

The AI was used to support the main stages of the GLD workflow: survey intake, source-file identification, organization of the GLD folder structure, use of the canonical do-file template, conservative harmonization of supported variables, discrepancy tracing, issue logging, quality-check support, and drafting of Country Survey Details documentation. The harmonizer retained responsibility for methodological judgment, including interpretation of survey structure, adjudication of ambiguous mappings, validation of whether coding choices were defensible under GLD standards, and approval of final comparability claims.

In practice, the interaction was iterative. The AI handled a substantial share of the broad work: inspecting files, synthesizing documentation, producing first-pass coding, tracing discrepancies, and updating documentation. The harmonizer focused on the deep work: challenging assumptions, deciding how conservative to be, reviewing edge cases, and determining what could be defended in the final output. This division of labor is important because it reflects the production model the GLD would actually need. The value of AI is not that it removes the need for expert review. It is that it allows expert review to be applied more selectively, where it matters most. 

### What the AI contributed

The first contribution was at the intake stage. The AI reviewed the raw folders, questionnaires, and technical reports for both rounds, identified the datasets relevant for Phase 1 employment harmonization, inspected identifiers and merge structure, and assembled the working person-level file base required for coding. In a traditional workflow, much of this work would be done manually before substantive harmonization could begin.

The second contribution was reconstruction of survey structure. The AI clarified that GLD harmonization would rely on Phase 1 only, reviewed the technical documentation to understand the role of the 1-2-3 system, and reconstructed the relationship between the Kinshasa-first rollout in 2004 and the broader provincial structure that followed, as well as the more integrated design used in 2012. This was necessary because the structure of the surveys was not transparent from raw files alone.

The third contribution was a conservative first pass of the harmonization itself. Using the questionnaire and raw data jointly, the AI produced first-pass harmonizations for identifiers, weights, survey-design variables, demographics, education, labor variables, wages, industry, occupation, and subnational geography. Unsupported GLD variables were left missing rather than filled through weak mappings. This is worth emphasizing. The value was not only speed. It was disciplined first-pass production under incomplete information.

The fourth contribution was discrepancy tracing. This was particularly important for labor status. Once the GLD labor-status coding was compared with the derived labor-status variable in the raw data, large mismatch groups became visible, including roughly 1,035 cases that were employed in the derived variable but outside the labor force under the first-pass GLD logic. The AI helped identify those groups, trace them back to questionnaire skip patterns. It became clear that this group represents individuals who were absent in the past 7 days and have a job to return to. While the ILO standard has a strict job attachment test for those who were absent in the past 7 days, in the COD E123, the job attachment was simply whether they had a job to return to, regardless of the reason for absence. 

The fifth contribution was in areas where initial interpretations turned out to be incomplete. The AI helped establish that the 2012 occupation codes could be treated conservatively as grouped 3-digit ISCO-88 categories, revised wage coding to incorporate interval-based responses using bracket rules (i.e., lower bound value for the top-most, open-ended interval, and midpoint values for the rest) , identified stronger interview timing variables amid multiple date variables, and standardized subnational ids across rounds while preserving the fact that the raw data reflected the older 11-province structure.

The sixth contribution was documentation. The AI maintained issue logs, aligned do-file comments with survey-note content, interpreted quality-check outputs, and drafted and revised the COD Country Survey Details note. This helped ensure that what was learned during the harmonization was not left as tacit knowledge, but converted into assets that could be reused in future rounds. 

### Where human judgment remained essential

The case also makes clear where AI support stops and where human judgment remains indispensable. Final decisions on labor-status interpretation, occupation defensibility, wage treatment, geography claims, interview timing, and user-facing comparability language were not autonomous AI decisions. They were reviewed and approved by the harmonizer. That boundary matters. Without it, the speed of AI could easily outpace methodological defensibility. 

Several human interventions materially changed the output. The harmonizer required bracket-based wages to be incorporated rather than omitted, pushed for deeper inspection of occupation coding before treating it as usable, and directed the use of stronger interview timing variables and more careful documentation of the year-month distribution. More broadly, the harmonizer consistently enforced a principle of conservative harmonization: code what is clearly supported, leave unsupported variables missing, and document residual uncertainty rather than conceal it behind apparent completeness. 

This is an important point for management. The case does not show that AI can replace harmonizers. It shows that AI can reduce the burden of onboarding, tracing, and iteration, while the harmonizer remains responsible for the decisions that determine validity and comparability. 

### What was produced

The immediate outputs included survey-specific harmonization do-files for COD 2004 and COD 2012, issue logs, quality-check wrappers and outputs, updated technical-document folders, revised survey notes, and a combined Country Survey Details note. More importantly, the exercise produced a stronger reference package for future work on related rounds. That package now includes clarified treatment of survey phase, geography, labor-status interpretation, occupation coding, wage handling, and interview timing.

This is where the institutional value becomes clearer. The outputs are not merely temporary coding artifacts. They are survey-specific knowledge assets. Future harmonization of related rounds should therefore be less a matter of rediscovery and more one of controlled updating. In other words, the gains from AI support are not exhausted in the first round. They accumulate as the GLD builds reusable reference packages across survey families. 

### What this use case suggests for GLD

Three implications follow.

First, AI appears most valuable not in replacing expert judgment, but in compressing the onboarding-and-iteration burden of harmonization. In this case, it accelerated source triage, survey reconstruction, first-pass coding, discrepancy tracing, and documentation, all of which are costly in consultant time and particularly heavy in novel-survey settings. 

Second, the human-AI division of labor should be designed around comparative advantage. AI can handle large volumes of structured inspection, synthesis, and first-pass production quickly. Human review should remain concentrated where validity, comparability, and user-facing claims are at stake. That is not a fallback model. It is likely the right operating model for GLD. 

Third, the returns to this model are cumulative. Once a difficult survey family has been understood and documented, future rounds become less an exercise in rediscovery and more one of controlled updating. That is likely to be the setting in which an AI-integrated GLD would yield the highest returns. The strongest defensible claim from the COD experience is therefore not that AI replaced the harmonizer, but that it materially improved the efficiency, consistency, and reusability of the harmonization process in a difficult case. 
