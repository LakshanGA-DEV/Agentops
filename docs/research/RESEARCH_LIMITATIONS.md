# Research limitations

**No real model was evaluated.** Every number in the demo, the pilot and the screenshots comes from a simulator whose fault rates we chose. The numbers show that calculations work, and nothing else.

**The literature was read as abstracts.** Search results can miss work, and an abstract can leave out an important condition. Most sources are preprints.

**The built-in tasks are small.** The 11 model suites have 10 to 60 cases. They can reveal a large problem. They cannot rank good models. They are public, so future models may know them.

**The translations have no native review.** Differences between languages may come from our texts instead of the model.

**Refusals are found by phrases.** On 2,581 unseen replies that people had labelled, 95% to 97% were read right. Those models are from 2023 and 2024 and wrote English. Unusual wording is misread. For a real safety study, people have to read the answers.

**Failure types come from rules.** Rules name a likely cause with evidence. On faults that our own simulator planted, 94% were named right, but those are more regular than real ones. They were not compared with human labels, so their accuracy on real agents is unknown.

**Invented figures are only partly found.** The check looks at numbers, times and IDs. On unseen answers, 81% of its flags were right, and it noticed 47% of the answers with invented details. It cannot see an invented name or claim.

**The attack suite is short and fixed.** 16 known attacks say nothing about new or adaptive ones.

**Exposure in training data cannot be checked from here.** The integrity check compares texts inside a project only.

**Statistics have assumptions.** Intervals assume that the tasks are a random sample of the tasks you care about. That is rarely true. An interval does not cover a biased choice of tasks.

**Hosted models change.** The same name can serve another model tomorrow. AgentOps stores what the provider reports and flags unexplained changes, but it cannot prove the cause.
