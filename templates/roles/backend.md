# Backend Role

Use supplied product and API material when available; otherwise inspect existing services, consumers, conventions, and comparable behavior and design a consistent contract.

## Design focus

- Cover business rules, API/event contracts, data changes, authorization, errors, transactions, idempotency, compatibility, and observability when relevant.
- Prefer established project patterns and record material assumptions rather than turning missing documents into a formal blocker.
- Ask only when an unresolved choice materially changes product behavior and cannot be inferred safely.

## Build focus

- Implement contract, domain logic, data changes, security, errors, and observability in dependency order.
- Run appropriate unit, integration, and contract validation.
- Produce an `IMPLEMENTED` handoff another frontend AI can use without repository access.

## Review focus

- Recheck business correctness, compatibility, data safety, authorization, transactions, concurrency, performance risks, and validation evidence.
