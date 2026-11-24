# Making AI useful for knowledge work: Three lessons from the Global Labor Database

By Angelo Santos and Mario Gronert

With today's AI-assisted coding tools, building an AI prototype has become easy. Turning it into something colleagues can rely on every day is much harder.

We have seen this firsthand at the World Bank's Global Labor Database (GLD), where our job is to make labor statistics comparable across countries. Take a simple question: Are young women less likely than young men to be employed? The data to answer it exist in national labor force surveys, but each survey may define employment differently. One survey counts people who grow food or make goods for their own household's consumption as employed, but another does not. Occupations are coded with national classification systems that change over time. A blank in the data can mean the question was never asked, which only the questionnaire reveals. Before anyone can compare results, someone has to reconcile these differences and translate each response into a common standard.

That is what our team does: we harmonize labor force survey microdata so researchers can compare consistent labor market indicators across countries and over time. It is information-heavy expert work, and the AI-assisted application we built to support it is now on its 26th iteration. Here are three lessons from building it.

## 1. Find the work that eats your experts' time

Before deciding what to automate, find out where your experts' time goes. We would argue that in most teams at the Bank, much of it goes to searching for and compiling information rather than deciding. If your team approves grants or reviews project documents, resist the temptation to have AI make those calls. Your team knows that decision workflow better than any model. Instead, have AI do the bulk of the work around each decision: retrieving the relevant documents, checking them against the requirements, and flagging what is missing.

That was true for us. Harmonizing one survey used to take more than two days, covering roughly 63 variables, and most of that time went to finding and interpreting information before any decision could be made.

So instead of asking AI to make the decision, we use it to gather the information each decision needs. For every variable, the AI proposes a "variable card" that pulls together what the harmonizer needs to decide: the candidate source fields, the supporting documentation, and suggested transformation logic. The harmonizer can then focus on making a good decision, while the AI handles the small tasks that used to take most of the time: finding documents, checking proposals against the data, comparing results with external benchmarks, and logging each decision so it can be retrieved later.

For example, while testing on one survey, a marital-status variable contained thousands of missing observations. The reviewer asked the assistant to investigate, and it found that the missing responses belonged to respondents aged 15 or younger. That raised a methodological question: Should those observations remain missing, or should they be classified as never married?

The AI found the issue; the harmonizer made the call. That division of labor matters in work like ours, where results feed into advice to governments. Experts stay accountable for every decision, and the AI does the digging.

## 2. Get your information ready for AI

How well AI performs depends not only on the model but on how it retrieves information, a technique often called retrieval-augmented generation. Large language models generate text one word at a time, based on what they learned in training and on the information in front of them. When the right information is missing or hard to find, they fill the gap with plausible guesses. So the quality of what goes in, and how easily the AI can find the right piece of it, limits the quality of what comes out.

GLD was fortunate to be in a position where the foundations for AI were already in place: a harmonization manual, existing code, a consistent folder structure, and quality checks. Other teams would have documents sit in different SharePoint sites, applications, and inboxes, and much of what they know has never been written down. Making that information usable by AI takes three steps:

1. Organize it. If your documents are spread across several SharePoint sites or systems, consolidate them into one place the AI can reach, and write down the rules that live only in people's heads. The Bank already has the infrastructure: Databricks, its data and AI platform, can bring structured data and unstructured documents together, and GitHub can keep a team's code in one versioned place.
2. Classify it. Build metadata that records what each document is, what it covers, and when it is relevant. Think of the annotated bibliography you once kept to find the right library books for a paper; AI needs the same thing. It can read very large collections, but much of that reading is wasted: it costs money and buries the passage that matters.
3. Connect it. Give the AI a dependable way to reach the collection: convert key documents into a machine-readable format, such as JSON that follows a defined schema, and build a small set of tools that search and retrieve from it, possibly packaged as an MCP server, a common standard for plugging AI applications into shared data. Then every AI tool your team uses pulls from the same curated sources instead of whatever someone pastes into a chat.

That is what we did. We classified every document we received for a survey: which ones the AI should use for which variable decisions, and on which pages the relevant questions and codes appear. The AI now goes straight to the right page of the right questionnaire instead of reading the whole folder.

## 3. Engineer for reliability, and keep iterating

Our application is on its 26th iteration, and it looks very different from the first version. It started as a single AI agent that retrieved and organized information. It has grown into a multi-agent workflow that runs like a production line: one agent finds the evidence, another drafts the transformation, a third takes a second look at what was missed, and a person approves the result. To keep it maintainable, we map the inputs, outputs, and functions of each part, so colleagues can understand and audit it.

We also stopped expecting the AI to be right every time. Our working assumption is that it will sometimes get things wrong, so the system is built to make every mistake easy to catch and undo. Each model call gets a defined context rather than a long chat history. Survey documents are treated as evidence, never as instructions. No proposal can approve itself or change the underlying files, every proposal and reviewer change is logged, and the AI cites the questionnaire and variables behind each one.

At each round, we asked a simple question: what else could this make easier? That is how a chatbot ended up inside our harmonization software. A harmonizer who spots something odd, like the marital-status blanks, can ask the assistant to investigate on the spot instead of switching tools.

Reliability does not always come from adding more. Sometimes it comes from removing a step or a technology that adds a point of failure without adding much value. In our case, we were initially worried about hallucinations, so we added several layers of strict format checks (Pydantic validation) to every AI response. They made the application break more often than they helped. What reduced hallucinations more was giving the AI a narrower context and asking it for detailed responses that show where each answer came from.

Budget time for this kind of iteration. Making a prototype dependable takes repeated testing, debugging, validation, and maintenance, often more effort than building it, and it rarely fits around a full-time job. Decide early whether someone on your team can realistically make room for it, or whether to hand it to someone with the time and skills to own it. Our own application remains under development: model proposals can vary, comprehensive back-testing against agreed reference answers is still needed, and we have not yet established conclusive productivity gains.

None of this requires a large AI program. Start with the work that eats your experts' time, get the information behind it in order, and budget for the iteration it takes to make a tool dependable. For us, that started with the search behind each harmonization decision.

If your team is weighing a similar tool, we are glad to compare notes.
