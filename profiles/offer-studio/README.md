# Offer studio profile

Status: experimental Policy DSL v1 profile (Scope task P-01).

The profile answers two questions about one offer revision: is the offer ready for a
human review, and does the customer's approval still apply? It never publishes an offer,
collects a payment or records an approval.

## Request

`schemas/offer-studio-request.schema.json` is closed. Every field is required.

| Request fact | Policy symbol | `true` | `false` | `null` |
| --- | --- | --- | --- | --- |
| `client_data_confirmed` | `CLIENT_DATA` | `CONFIRMED` | `REJECTED` | `MISSING` |
| `staging_ready` | `STAGING` | `CONFIRMED` | `REJECTED` | `MISSING` |
| `capacity_confirmed` | `CAPACITY` | `CONFIRMED` | `REJECTED` | `MISSING` |

Use `null` when nobody has confirmed the fact. A revision is the SHA-256 of the exact
offer content, so a changed price, date or scope always gives a new revision. The caller
computes the digest and proves the facts; the profile checks only their form.

## Decision

| Offer status | When |
| --- | --- |
| `WAITING_INPUT` | at least one fact is missing |
| `BLOCKED` | no fact is missing and at least one is negative |
| `READY_FOR_HUMAN_REVIEW` | all facts are confirmed |

| Approval status | When |
| --- | --- |
| `NOT_APPROVED` | there is no approved revision |
| `CURRENT` | the approved revision is the current revision |
| `REAPPROVAL_REQUIRED` | the approved revision differs from the current revision |

The two statuses are independent: a ready offer can still need a new approval. The
decision keeps the approved revision unchanged. Every decision forbids `COLLECT_PAYMENT`
and `PUBLISH_OFFER`, and the evaluator rejects a policy that loses this prohibition.

## Files

- `offer-studio.policy`: the rules.
- `reference_engine.py`: the closed vocabulary, the fact mapping and the evaluator.
- `schemas/offer-studio-request.schema.json`, `schemas/offer-studio-decision.schema.json`.

The evaluator checks every rule before it evaluates one, so an unknown symbol, value or
directive is an error even in a rule that does not match. This is a reviewed profile; see
[`docs/VALIDATION_PATH.md`](../../docs/VALIDATION_PATH.md) for the steps that apply.

## Use

```bash
python3 profiles/offer-studio/reference_engine.py decide --request request.json
```
