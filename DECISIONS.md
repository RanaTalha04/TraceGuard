# Engineering decisions

> Draft written while building. Rewrite it in your own words before sharing.

**1. What is the most dangerous assumption in this problem?**
That a record means what it says just because it parses. Duplicates, late events, events from the wrong
source, reused transaction IDs and persuasive support notes all *look* valid. The worst version of this
is trusting whichever record arrived last. Every rule here exists to avoid that: state comes only from
validated `payments` records, and is computed so that arrival order cannot matter.

**2. Which part must not depend on an LLM, and why?**
The status, the totals and the evidence set. They have to be reproducible, auditable, and immune to
adversarial text. An LLM is non-deterministic and can be steered by input it reads (the support note
in O-207 shows this). So the model only classifies intent and optionally rewords text, and
`guard_explanation` rejects any wording that names a different status, repeats injected instructions or
cites unknown event IDs.

**3. When is UNKNOWN the right answer?**
Whenever the records contradict each other or are incomplete in a way that changes the money:
conflicting order values, conflicting transaction or event identities, over-capture, over-refund, bad
references, currency mismatches, a corrupted payment record, an essential tool that never answered, or
simply no captures and no failures. A wrong PAID is worse than an honest UNKNOWN that lists exactly
which events need a human.

**4. What was the hardest bug you found, and how did you verify the fix?**
The failing test I hit: the frontend test `turns cited event ids into chips that select the event`
failed with the spy called 0 times. The cause was that React Testing Library cleans up between tests
automatically only when Vitest globals are enabled, and they weren't. The previous test's render was
still mounted, so `getAllByRole("button", {name: "o1"})[0]` clicked a chip wired to a no-op handler.
The fix was an explicit `afterEach(cleanup)` in `src/test-setup.ts`. I re-ran the suite, which now
passes 3/3.

A subtler design bug, caught before it shipped: event-ID clashes *across orders* in the same tenant
were invisible, because each tool only returned that order's records. `EventStore.records_for` now
also returns records elsewhere in the tenant that share an event ID, and
`test_event_id_clash_across_orders_in_same_tenant_is_detected` covers it.

**5. Which approach or AI-generated suggestion did you reject, and why?**
Letting the LLM read the whole event log and "reason out" the status. It would be fragile and
non-deterministic, and the injection case makes it unsafe. I also rejected marking every duplicate as
MEDIUM confidence. Redelivery is normal for at-least-once pipelines and dedup resolves it fully, so
it shouldn't weaken the answer (the spec example shows HIGH with a duplicate).

**6. What would break first at one million events per day?**
The in-memory store and the overview page. The overview reconciles every order on every request, which
is O(all events) per page load, and uploads live in process memory. Next steps would be an indexed
store keyed on `(tenant_id, order_id)` and `(tenant_id, event_id)`, incremental reconciliation
triggered on ingest, cached results, and pagination. The thread-per-call timeout would also need to
become async I/O with real client-side timeouts.

**7. If you had one more day, what would you improve first?**
A persistent store with per-tenant authorisation (today any caller can query any tenant), and a
proper chargeback lifecycle (won/lost/closed). Then a real optional LLM adapter behind the
`LanguageModel` protocol, with the same guard.
