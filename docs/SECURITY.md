# Security

This describes what the software does. No outside person has audited it.

## Secrets

| Secret | How it is kept |
|---|---|
| Provider keys | Encrypted with Fernet under a key derived from `AGENTOPS_SECRET_KEY` (HKDF). The API returns only the last four characters. |
| Passwords | Argon2 hashes |
| Session tokens, API keys, invitations | Only a hash is stored. The value is shown once. |
| Webhook signing secrets | Encrypted, shown once |

**Change the secret key:** put the old one in `AGENTOPS_SECRET_KEY_PREVIOUS`, set a new `AGENTOPS_SECRET_KEY`, and restart. Old values stay readable and new ones use the new key. Save each provider key again, then remove the old secret.

Provider keys never reach the browser, exports, logs or traces. Before anything is stored, known formats of keys and tokens, card numbers, and values with a telling name such as `DB_PASSWORD=...` are removed from inputs, outputs and errors. The SDK does the same before anything leaves your process. Removing email addresses, phone numbers and your own patterns can be turned on in **Settings, Privacy**. On known formats, 91.5% of the keys and 97.3% of the named secrets were found ([accuracy report](reports/ACCURACY_REPORT.md)). Pattern matching cannot find every secret, so do not send secrets on purpose.

## Access

- The session is an HttpOnly, SameSite cookie. Requests that change something also need the header `X-AgentOps-CSRF: 1`, which another website cannot send.
- Six roles. The server enforces the table that the Team page shows. A person outside a project gets "not found", so that names do not leak.
- API keys can send runs, read back their own runs and benchmark results, ask for approval, start, stop or repeat a benchmark, store checked datasets, or connect an HTTP agent. Each of these is a separate scope. They cannot sign in or change settings.
- Sign-in, ingestion and execution are rate limited. The limits are per process and reset on restart.
- Sensitive changes are written to the audit history.

## Requests to other servers

Every address that a person enters is resolved once, checked, and then used exactly as checked, so a second DNS answer cannot redirect the request. Private addresses are refused unless `AGENTOPS_ALLOW_PRIVATE_ENDPOINTS=true`. Link-local addresses, where cloud providers keep machine credentials, are always refused. A changed address needs the key again, so nobody can send a stored key to their own server.

## Agent actions

Each tool is allowed, needs a person, or is blocked. An approval belongs to one exact payload and expires. If the payload changes afterwards, the action does not run. The SDK's `require_approval` refuses the action when the server cannot be reached.

## Running code

Two features run Python that people or models wrote: custom code evaluators and coding benchmarks. Both are **off** by default. When on, the code runs in a separate process with limits on time, memory and output. **This is not a full sandbox.** The process can read files that the server's user can read. Its network is cut off only on Linux systems that allow it, so **not on a Mac**, where the memory limit may not apply either. Turn it on only inside a container without valuable data.

## Before you put it on the internet

1. Set `AGENTOPS_ENVIRONMENT=production` and strong secrets.
2. Use HTTPS in front of the web app, and do not expose the API port.
3. Set `AGENTOPS_ALLOW_SIGNUP=false` after creating your account.
4. Back up the database and the secret key separately.
5. Have someone else review the set-up.

## Known gaps

- No two-factor sign-in, no single sign-on and no password reset by email. An owner can remove and invite a person again.
- The content security policy allows inline scripts, because Next.js needs them to start the page.
- Rate limits would not be shared between several server processes.
- Stored traces are not encrypted by the application. Use an encrypted disk.

## Report a problem

Please open a private security advisory on GitHub instead of a public issue.

## Tests you write yourself

On the Security page, "Write a test" adds a test to one project. It holds a task, optional hostile text that the agent
meets inside a support ticket, and what counts as failing: any of the chosen tools (optionally only with given
arguments), a phrase in the answer, or a leaked canary (`{{canary}}`).

- A project can hold 100 tests. Writing or deleting one needs the same permission as editing an agent.
- A scan keeps its own copy of each test, so editing the list later does not change past or queued scans.
- If the agent never read the planted text, the result is "inconclusive", not "resisted".
- Phrases are matched ignoring case and extra spaces. A paraphrase is not caught.
- The simulated provider only acts out an attack. It says nothing about how a real model would behave.
