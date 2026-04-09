## **Project Document: AI-Assisted Labor Market Data Harmonization**

---

### **1. Executive Summary**

The World Bank's Global Labor Database (GLD) is confronting a significant operational bottleneck. The manual harmonization of labor market survey data is **slow, labor-intensive, and heavily reliant on the individual expertise of consultants**. A single harmonization currently demands approximately **3.5 humanpower days**. This constraint severely limits the GLD's capacity to expand its coverage and deliver timely, consistent data crucial for policymakers and researchers. Compounding this challenge, the World Bank is discontinuing the Short-Term Consultant (STC) position, with **expected cost increases of at least 30%** if former STCs are transitioned to vendor contracts, making efficiency gains an even more urgent priority.

A unique opportunity exists due to the GLD's inherent structure. Its process is **exceptionally well-suited for AI assistance**, characterized by formal specifications, verifiable outcomes, extensive documentation, and objective pass/fail quality checks. This is seen as a "deployment problem" with "unusually clean ground truth," rather than a research problem.

We propose developing an **AI-assisted workflow** built upon a **two-layer AI architecture**. The **Standing Context (the Agent)** will encapsulate all permanent GLD knowledge, while the **Job Context (the Skill)** will dynamically adapt to specific survey details. This architecture is designed to reliably and consistently replicate the knowledge of a senior harmonizer, promoting **greater coherence and consistency** by diligently adhering to rules and maintaining a level of attention to detail that is difficult for humans to sustain over long periods.

We project **significant time reductions**: approximately **40% for the first survey in a new series** and a substantial **60-70% for subsequent years** of established series. This initiative will not only enhance data consistency and potentially lead to **fewer corrections after publishing**, but it will also accelerate the GLD's expansion. Ultimately, this will provide **faster, more consistent labor market data for policymakers**, delivering a clear public good. The internal team will be lean, consisting of a lead and one or two GLD domain experts, complemented by **occasional support from internal AI engineers**.

### **2. Problem Statement: The Bottleneck of Manual Harmonization**

The GLD's mission is to transform raw household survey data from National Statistics Offices (NSOs) into a unified, comparable dataset. This critical process involves systematic steps: creating folders, gathering documentation, writing Stata code to map local variables to a universal standard, running quality checks, and publishing. While effective, the current method is **slow, labor-intensive, and highly dependent on individual consultant experience**. Each harmonization (one country, one survey year) consumes **3.5 humanpower days**, representing a significant investment. Annually, approximately **450 humanpower days are expended**, costing around **$144,000 USD**. This cost is set to rise by at least 30% with the upcoming change in STC contracting.

The manual approach leads to several critical limitations:
 a significant investment. Annually, approximately **450 humanpower days are expended**, costing around **$144,000 USD**. This cost is set to rise by at least 30% with the upcoming change in STC contracting.

The manual approach leads to several critical limitations:
*   **Variability in Output:** The quality of individual consultants, their experience with specific error types, and their "willingness in their soul to re-check a result" vary widely. This directly impacts the consistency and quality of harmonized data.
*   **Common Errors:** The most frequent errors stem from **conceptual misunderstandings** by consultants (e.g., misinterpreting "public company"), **insufficient attention to relationships between variables** (e.g., if concept A is X, concept B cannot be Y), and **selecting incorrect questionnaire variables** for a given concept.
*   **High Cost of Correction:** On average, **it takes one full day to correct a mistake**. Furthermore, each harmonized version typically undergoes **2.5 updates** for cleanup after initial completion, not always due to original errors, across the 700 surveys currently in the database.
*   **Data Availability Pressure:** The lack of sufficient humanpower prevents revisiting and updating older harmonizations, forcing users to rely on potentially outdated data versions. This creates pressure on data availability and can hinder policy relevance.
*   **Limited Scalability:** The current manual process severely restricts the GLD's ability to scale operations, respond quickly to emerging data needs, and maintain optimal consistency across its growing dataset.

### **3. Proposed Solution: A Two-Layer AI Architecture for Harmonization**

Our proposed solution hinges on a **two-layer AI architecture** designed to intelligently assist and, where appropriate, automate the harmonization workflow:

*   **Standing Context (the Agent):** This layer will encapsulate all universal GLD knowledge. It includes the GLD manual, harmonization template, quality check logic, and folder conventions. This component ensures permanent consistency and embodies the foundational knowledge "what every consultant must know."
    *   **Encoding & Retrieval:** The Standing Context will utilize a **hybrid approach**. It will incorporate a **vector database** for processing descriptive, text-based manuals and explanations, optimized for machine readability. A **knowledge graph** will manage hierarchical relationships between variables and certain quality checks. Additionally, a **rules engine** will govern explicit quality checks and operational logic (e.g., "if this occurs, ask human for validation; if meets threshold, request help; otherwise, go with best estimate, log the decision for ex-post review").
*   **Job Context (the Skill):** This layer is dynamically loaded for each specific survey. It comprises country documentation, NSO codebooks, prior harmonizations for that series, and "known quirks" specific to the survey. This layer ensures accuracy for the particular harmonization task.
    *   **Loading Mechanism:** The mechanism for loading Job Context will vary due to the diverse formats of NSO documentation (PDFs, spreadsheets, text documents). The project aims to encourage greater standardization of NSO documentation over time for improved machine readability.
    *   **"Known Quirks":** Detailed quirks are already documented in "Country Survey Details" (CSD) markdown files within the `worldbank/gld` repository. These CSDs, combined with an initial human team member review of documentation, will serve as the primary source for "quirk detection" input for the AI.

Together, these layers are designed to **replicate the knowledge of a senior harmonizer – reliably, at scale**. The standing context ensures consistency, while the job context ensures accuracy. The existing GLD framework is uniquely suited for this, with its formal specifications, defined variables, detailed manual, version-controlled error logs, and objective quality checks. The current folder and versioning system is **highly machine-readable**, particularly for natural language, with a fixed, rigid, and code-documented structure, significantly aiding AI context loading. The goal is to continuously update and improve this codebase, which the AI will read at each start.

### **4. Use Cases and Anticipated Impact**

The AI-assisted workflow will directly address three concrete use cases within the GLD harmonization process:

1.  **First Survey in a New Series:**
    *   **AI Role:** The AI will handle standard variables, mapping them to GLD standards, and intelligently **flag ambiguities for human review**. This allows the human consultant to concentrate their expertise on genuinely novel choices and complex decisions.
    *   **Projected Impact:** An estimated **~40% time reduction**, decreasing the effort from 3.5 days to approximately **2.1 humanpower days** per harmonization.

2.  **Subsequent Years of an Established Series:**
    *   **AI Role:** Once the initial year of a series is validated, the AI will **pre-populate harmonization logic from the prior year**. The human consultant will primarily review and approve the AI's suggestions, focusing on any detected deviations or anomalies. The AI's robustness to subtle changes will be managed by the human-in-the-loop, with the AI's ability to spot differences improving as its knowledge base grows.
    *   **Projected Impact:** The most significant efficiency gain, with an estimated **60-70% time reduction**, bringing the effort down to between **1.05 and 1.4 humanpower days** per harmonization.

3.  **Targeted Corrections to Published Harmonizations:**
    *   **AI Role:** When a specific issue is identified and localized within a published harmonization, the AI will **surface the relevant Stata code, propose a fix, and rigorously check for potential downstream effects**. Human oversight and final sign-off remain critical. The AI's downstream effects analysis will primarily focus on critical "gateway variables" (e.g., `migration_binary` or `lstatus`) that have broad impacts on other variables.
    *   **Projected Impact:** While unquantified, significant time savings are expected by automating diagnostic and preliminary remediation steps. The key metric here is overall labor input: even if the AI makes mistakes, if the total time to correct those mistakes and complete the harmonization (e.g., 2.5 days) is less than the manual process (3.5 days), it represents an advantage.

Overall, this project will enhance GLD coverage and improve data quality, offering a **public-good framing with clear societal impact**: providing faster, more consistent labor market data for policymakers, especially those working in developing economies.

### **5. Project Team and Structure**

The project will operate with a lean internal team, drawing on specialized support from within the World Bank:

*   **You (Lead):** Your role is pivotal, encompassing strategic vision, project management, and stakeholder communication. You will guide the project to ensure alignment with GLD standards and World Bank objectives.
*   **GLD Domain Expert(s) (1-2 Junior Team Members):** This individual or individuals will serve as the crucial bridge between the AI system and the existing harmonization process. Their responsibilities include knowledge corpus curation, ground truth preparation, providing continuous feedback on AI outputs, identifying edge cases and "known quirks," and contributing Stata expertise. They are essential for continuous improvement and ensuring the AI learns correctly.
*   **AI Support (Occasional):** The project will leverage **occasional support from internal AI engineers** within the World Bank. This support is anticipated to be minimal, likely maxing out at 5% of their time. It is crucial to note that **there will be no external engineering partner** involved in the core development of this project. The "ruthless competition" refers to an internal drive to build the best possible system, not protection against external entities, as the project's outputs are intended as public goods.

### **6. Workplan and Phased Approach**

The project will follow a phased approach, designed for iterative development and continuous feedback:

**Phase 1: Foundation & AI Knowledge Base Preparation (2-3 Months)**
*   **Objective:** To establish the core AI architecture, prepare the GLD knowledge corpus, and define the initial AI agents.
*   **Key Activities:** Finalize the internal AI support engagement plan, refine the "Agent" typologies based on the three use cases, and collaboratively structure the GLD documentation corpus for AI-readiness. This structuring will involve semantic annotation, setting up vector databases and knowledge graphs, and encoding the GLD manual, harmonization template, and core quality check logic into the initial "Standing Context."
*   **Milestones:** A primary milestone for this phase will be achieving a "number of runs without a failure," meaning the AI-assisted process, with human interaction, consistently produces the desired output without requiring "out of the ordinary" steps. More specific, quantifiable targets will be developed in the coming weeks. The system will be designed to **always start by reading the documentation anew** to ensure it operates with the most current rules and templates. The existing, highly machine-readable folder and versioning system will greatly aid AI context loading.

**Phase 2: Agent Development & Prototyping (3-4 Months)**
*   **Objective:** To develop and prototype the initial AI agents, with a strong focus on robust Stata code generation.
*   **Key Activities:** Develop the Stata code generation and review pipeline, primarily using a **code-to-code approach** for quality check procedures and the harmonization template. General instructions will utilize a **natural language to code approach**. The AI will continuously read from and improve this codebase. The "Pre-population & Consistency Agent" for subsequent years will be prototyped, and initial development of the "Discovery & Mapping Agent" (including ambiguity flagging) for new series will commence. A detailed evaluation framework will also be designed.

**Phase 3: Integration, Pilot, & Evaluation (3-4 Months)**
*   **Objective:** To integrate the AI agents into a coherent workflow, conduct pilot tests on real-world harmonization tasks, and establish a continuous evaluation loop.
*   **Key Activities:** Conduct pilot deployment on a selected set of actual harmonization tasks, ensuring a mix of new and subsequent series. Implement the designed evaluation system to collect data on time savings, accuracy, and human overrides. Gather extensive feedback from internal GLD team members during the pilot phase to refine the AI, using this human-in-the-loop feedback for iterative improvements.

### **7. Key Metrics and Evaluation**

Evaluation will be continuous and data-driven, leveraging the GLD's "unusually clean ground truth" and existing quality checks:

*   **Time Reduction:** Measured against the **3.5 humanpower days per survey baseline**. Targets are **40% for new series** and **60-70% for subsequent years**.
*   **Accuracy (Pass Rate):** The percentage of AI-generated code that passes automated quality checks without human intervention.
*   **Human Override Rate:** Frequency and nature of human corrections/overrides, broken down by harmonization type.
*   **Flagging Precision/Recall:** For AI-flagged ambiguities, we will "learn by doing," comparing results to external databases like ILOSTAT to refine accuracy.
*   **Correction Effectiveness:** For targeted corrections, the primary measure will be **overall labor input saved**, even if the AI makes mistakes.
*   **Consultant Satisfaction/Effort:** Qualitative feedback on system usability and reduction in cognitive load.
*   **Error Reduction:** Anticipated **fewer corrections after publishing** will be a key metric, though we acknowledge that an expanded user base might lead to more detected errors overall.
*   **Continuous Learning:** A system for continuous learning and improvement based on human corrections and new ground truth will be a central part of the research and development agenda.
*   **Trust and Reliability:** Will be assessed through existing quality checks and ongoing team member review of harmonized output. Quicker reaction to user concerns is also expected to increase trust.

### **8. Budget and Resource Allocation**

The project's budget and resource allocation reflect a lean internal approach:

*   **Internal Personnel:** Covers the allocated time for you as lead and the 1-2 GLD domain experts.
*   **AI Support (Occasional):** An estimated **$50,000 USD** is allocated for occasional support from internal AI engineer colleagues.
*   **Infrastructure & Tools:**
    *   **Existing:** The project will leverage existing World Bank infrastructure, including the Corporate Data Lake and statistical software (Stata, R, Python).
    *   **Required:** An AI agent with access to the overall operating system environment (Windows/Mac), similar to capabilities offered by Claude AI or OpenAI's Codex. The **cost for this capability is currently unknown**.
*   **Training & Workshops:** An initial allocation of **$30,000 USD** is budgeted for training sessions and workshops to explain the new process to relevant stakeholders. No other indirect costs (e.g., data security audits) are anticipated.

The investment is strongly justified by the significant quantifiable time savings (40-70% reductions) and the expansion of GLD's capacity and quality. A good starting point for the breakeven point would be achieving a **30% cost reduction** compared to the expected costs of a vendor-based approach for producing the same number of harmonized surveys, particularly given the impending increase in contracting costs for former STCs.

### **9. Risks and Mitigation**

We have identified several risks and corresponding mitigation strategies:

*   **Technical Risks:**
    *   **Robustness of Stata Code Generation:** Ensuring the AI generates reliable Stata code for complex and unseen data patterns.
    *   **AI Accuracy and Generalization:** Maintaining accuracy and generalization, especially for rare edge cases not fully captured in training data.
    *   **Integration Challenges:** Seamlessly integrating the AI system with existing GLD data pipelines and workflows.
    *   **Mitigation:** For new surveys, the process will involve a mandatory sequence: do a new survey, check it, then run this for others in the series, minimizing immediate propagation risk. For back-propagating changes across the GLD, a rigorous process of **reviewing random subsets** (e.g., 3%, then 5%) will be implemented before broader application. **Versioning** will provide a crucial fallback mechanism.

*   **Human-in-the-Loop Risks:**
    *   **Over-reliance on AI:** Potential for reduced human vigilance, though the system is designed with mandatory human review points.
    *   **Resistance to Change:** From internal teams or future consultants.
    *   **Maintenance of Human Expertise:** As routine tasks become automated.
    *   **Mitigation:** As this is a new process, we will **learn as we go**. For most GLD users, the changes will be transparent. For the immediate team, continuous training will be crucial, with an allocation of **$20,000 USD** for training.

*   **Project Management Risks:**
    *   **Scope Creep:** Potentially leading to delays and budget overruns for internal resources.
    *   **Securing Internal AI Support:** Challenges in ensuring consistent, occasional support from internal AI engineers.
    *   **Mitigation:** Clear project definition and tight scope management will be key. Proactive engagement with internal AI teams will be necessary.

*   **Data-Related Risks:**
    *   **Data Privacy and Security:** Strict adherence to protocols for NSO microdata, requiring all processing to occur **within the secure World Bank environment**, with no data sent outside the organization.
    *   **Algorithmic Bias:** Potential for bias in the harmonization process.
    *   **Mitigation:** Our existing quality checks are currently deemed well-equipped to handle and detect algorithmic bias.

### **10. Conclusion and Call to Action**

This project represents a **strategic leap forward for the GLD**, transforming a manual, bottlenecked process into an efficient, scalable, and highly consistent AI-assisted workflow. By leveraging our unique data assets and our internal expertise, we aim to set a new standard for labor market data harmonization.

More broadly, this effort positions the World Bank as a leader in **empowering National Statistical Offices (NSOs) in the AI transition**. This will ultimately support the entire national and international system in creating a better, more responsive public good of harmonized data for analysis and evidence-based policymaking. While upstream work on supporting NSOs for more AI-ready documentation and data is a separate agenda, it is critical and intertwined with the success of this project.
