# Synthetic call scripts

Five short agent/customer calls, written for this project, for a bank that does
not exist: **Northwind Bank**. No real bank, insurer or company is named, and no
real customer data of any kind appears here. Every name, number, card, policy
and reference is invented.

They exist because the call-audit demo needs calls, and real recorded calls are
exactly the thing nobody should be handing to a side project. These are run
through Windows' built-in text-to-speech voices to produce the audio in
`../audio/` (gitignored). The scripts themselves are our own text, so they are
committed.

Format read by `backend/scripts/make_calls.py`:

```
# anything after a hash is a comment
# voice AGENT = female    -- except this, which picks the voice
# voice CUSTOMER = any
AGENT: one turn of speech
CUSTOMER: one turn of speech
```

`AGENT` and `CUSTOMER` always get different voices, and each gets one matching
the gender its `# voice` line declares (`male`, `female`, or `any` for a speaker
the dialogue never genders). The declaration lives here rather than in the
generator because this is where the NAME lives: "this is Priya" and "female" are
one fact, and splitting them across two files is how they drift apart - which
they did, until every agent was being read by the same male voice.

If you rename a character, update their `# voice` line and any `sir`/`ma'am`
with it.

What this is not: a benchmark. The scripts were written by the same person who
wrote `backend/checklists/bfsi_call_audit.json`, so the checklist is being
tested against material written with it in mind. And text-to-speech is far
cleaner than a real phone line - no codec artefacts, no crosstalk, no
background noise, one speaker at a time. See the README's "Call audit demo
(synthetic)" section.
