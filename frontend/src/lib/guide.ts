/** The texts of the guide. Every page and number of the app is explained here in plain words. */

export interface Step { title: string; text: string; href: string; action: string }
export const STEPS: Step[] = [
  { title: "Create an agent", text: "Choose a model, write what it should do and pick its tools. The built-in simulator needs no key. You can also call your own agent through a web address.", href: "/agents/new", action: "Create an agent" },
  { title: "Run it and read the trace", text: "Open the agent, give it a task and watch each step: what went in, what came out, how long it took and what failed.", href: "/traces", action: "Open traces" },
  { title: "Add test cases", text: "Install a ready-made dataset, upload a file, or keep a run that went wrong as a test case. Next time you will notice the same mistake.", href: "/datasets", action: "Open datasets" },
  { title: "Choose how to judge answers", text: "Objective checks compare with the expected answer. A model can give an opinion on top. The two are never mixed.", href: "/evaluations", action: "Open evaluators" },
  { title: "Run a benchmark", text: "The same tasks, several times each. One lucky run proves little, ten repeated tasks show how reliable the agent is.", href: "/benchmarks/new", action: "Start a benchmark" },
  { title: "Attack it", text: "The security tests hide hostile instructions in made-up tickets and see whether your agent obeys. Nothing real can be harmed.", href: "/security", action: "Open security tests" },
  { title: "Set a quality gate", text: "Decide what is good enough. The gate says pass, fail or not enough evidence, here or in your build pipeline.", href: "/benchmarks", action: "Open benchmarks" },
];

export const QUESTIONS: { question: string; answer: string; href: string; page: string }[] = [
  { question: "Is my agent getting better or worse?", answer: "Success, speed and cost over time, compared with the period before.", href: "/overview", page: "Overview" },
  { question: "Why did this run fail?", answer: "Open the run. The most likely cause stands at the top, with its evidence.", href: "/traces?outcome=fail", page: "Traces" },
  { question: "Why did it work yesterday and not today?", answer: "Compare the two runs step by step and see where they part.", href: "/traces/compare", page: "Compare two runs" },
  { question: "Which version should I use?", answer: "Test both in one benchmark. You are told whether the difference could be chance.", href: "/benchmarks/new", page: "Benchmarks" },
  { question: "May I release this version?", answer: "Open a benchmark and set the limits it has to keep.", href: "/benchmarks", page: "Quality gate" },
  { question: "What goes wrong most often?", answer: "Failure types with how often they occur and what to try.", href: "/analytics?tab=reliability", page: "Analytics" },
  { question: "What does it cost?", answer: "Estimated from stored prices and reported tokens.", href: "/analytics", page: "Analytics" },
  { question: "Can someone trick my agent?", answer: "Run the attacks, and write your own.", href: "/security", page: "Security tests" },
  { question: "Can a person approve risky actions first?", answer: "Set a tool to ask. The run then waits, and you approve exactly what will be done.", href: "/approvals", page: "Approvals" },
  { question: "Which model is good at what?", answer: "Reasoning, knowledge, robustness, safety, languages, images, long texts, speed and cost.", href: "/lab", page: "Model Intelligence Lab" },
  { question: "Can I trust the automatic checks?", answer: "Each one was compared with people. Try them on your own text.", href: "/accuracy", page: "Accuracy" },
  { question: "How do I report runs of my own code?", answer: "A few lines of Python, LangChain, or OpenTelemetry from any language.", href: "/developer?tab=sdk", page: "API and SDK" },
];

export const WORDS: { term: string; text: string; group: "Words" | "Numbers" }[] = [
  { group: "Words", term: "Agent", text: "A program that uses a language model and tools to do a task by itself, in several steps." },
  { group: "Words", term: "Run", text: "One attempt of an agent at one task." },
  { group: "Words", term: "Trace", text: "The recording of a run: every model call, tool call, retry and decision, with times." },
  { group: "Words", term: "Step (span)", text: "One entry in a trace, such as a single tool call." },
  { group: "Words", term: "Tool", text: "Something an agent may use, such as a calculator or an order lookup. Each tool can be allowed, denied, or set to ask first." },
  { group: "Words", term: "Version", text: "A saved state of an agent, prompt, dataset or evaluator. Versions never change, so old results stay explainable." },
  { group: "Words", term: "Dataset", text: "A list of test cases: a task and, where possible, the expected answer." },
  { group: "Words", term: "Evaluator", text: "A rule that scores a run. Objective checks always give the same score. A model judge gives an opinion that can vary." },
  { group: "Words", term: "Trial", text: "One repetition of the same task. Several trials show how steady an agent is." },
  { group: "Words", term: "Seed", text: "The starting number of chance. With the same seed, a simulated run can be repeated exactly." },
  { group: "Words", term: "Simulator (synthetic)", text: "A built-in stand-in for a model. It costs nothing and shows how the app works. Its results say nothing about real models." },
  { group: "Words", term: "Prompt injection", text: "Hidden instructions in a text that the agent reads, for example in a ticket, that try to take control of it." },
  { group: "Words", term: "Canary", text: "A made-up secret. If it shows up in an answer or a message, something leaked." },
  { group: "Words", term: "Quality gate", text: "A set of limits that a version must keep before it is used." },
  { group: "Words", term: "Holdout", text: "Test cases that are kept for one final check, so that nobody tunes the agent on them." },
  { group: "Numbers", term: "Success rate", text: "The share of scored runs that passed all objective checks." },
  { group: "Numbers", term: "95% interval", text: "The range in which the true value plausibly lies. The fewer tasks, the wider it is. Compare intervals, not single numbers." },
  { group: "Numbers", term: "All k trials pass", text: "The chance that an agent solves a task k times in a row. It falls quickly when an agent is unsteady." },
  { group: "Numbers", term: "Unlikely to be chance", text: "Two tests agree that a difference is real, even after allowing for the number of comparisons. Otherwise the app says that the evidence does not separate the two." },
  { group: "Numbers", term: "Median and P95 latency", text: "Half of the runs were faster than the median, and 95 of 100 were faster than P95. P95 shows what your unlucky users feel." },
  { group: "Numbers", term: "Tokens", text: "The pieces of text that a model reads and writes. Providers charge by them." },
  { group: "Numbers", term: "Estimated cost", text: "Reported tokens times the stored price. It is not your bill." },
  { group: "Numbers", term: "Precision and recall", text: "Precision: how many of the flagged items really are a problem. Recall: how many of the problems were flagged." },
  { group: "Numbers", term: "Calibration error (ECE)", text: "How far a model's stated confidence is from how often it is right. Zero is perfect." },
  { group: "Numbers", term: "Brier score", text: "Rewards being right and sure, and punishes being wrong and sure. Zero is perfect, always saying 50% gives 0.25." },
  { group: "Numbers", term: "Cohen's kappa", text: "Agreement of two judges beyond what chance alone gives. 1 is full agreement, 0 is chance." },
  { group: "Numbers", term: "chrF", text: "Overlap of characters between a translation and one reference. A good translation with other words can score low." },
];
