# Validation path of a domain profile

A policy passes separate checks before a decision exists. Each check answers one
question, and a later check never replaces an earlier one.

| Step | Question | Owner | Failure |
| --- | --- | --- | --- |
| 1. `parse` | Is the text valid Policy DSL, and is its IR closed? | this repository | `POLICY-SYNTAX-001`, `POLICY-SEMANTIC-001`, `POLICY-SECURITY-001` |
| 2. `validate_candidate` | May an untrusted author propose this? | this repository | `POLICY-SECURITY-001` |
| 3. Domain validation | Does the profile know every document, symbol, opcode and descriptor? | the profile | the error of the profile |
| 4. Evaluation | Which inert decision follows from this input? | the profile | the error of the profile |

No step has an effect. A decision is data, and a protected backend checks it again
before it acts (see [`LOGIC_FLOW.md`](LOGIC_FLOW.md)).

## Step 2 applies to generated policies only

`validate_candidate` accepts five opcodes: `REQUIRE`, `ALLOW`, `REPORT`, `VALIDATE` and
`RECORD`. It checks `DO` and `FORBID` alike.

- **Generated policy** (a model or another untrusted author): steps 1, 2, 3, 4.
- **Reviewed profile** in this repository: steps 1, 3, 4.

Do not add step 2 to a reviewed profile. `profiles/sales` forbids `APPLY_PROMOTION` and
`profiles/llm-credential` uses its own opcodes, so step 2 rejects both, as it should for
a generated policy. A generated policy that needs such an opcode needs a review, not a
wider list of opcodes.

## Step 3 is not optional

Steps 1 and 2 accept any well-formed uppercase name. A misspelled symbol such as
`SELECTED_PLAM` is valid Policy DSL, and only the profile can reject it. A new profile
must therefore reject, with its own error:

- a document name or version that it does not support;
- a symbol that is neither a binding nor an input of the profile;
- an opcode or a descriptor outside its closed list;
- a missing record in the decision.

`profiles/sales/reference_engine.py` joins steps 3 and 4: it rejects unknown names while
it evaluates a rule. A rule that does not match is not evaluated, so its actions are not
checked for that input. The decision matrix must cover every rule.

## Pin the checker

`dsl-manifest.json` records the SHA-256 of `tests/policy_dsl_check.py`, and
`tests/test_manifest.py` keeps that digest current. A profile outside this repository
records the commit of `wellmanifest/policy-dsl` and this digest, and compares the digest
before it loads the file. Do not load the checker from a branch.

```bash
git show <commit>:tests/policy_dsl_check.py | sha256sum
```

## Tests

`tests/test_validation_path.py` proves each step separately: syntax, unknown names, the
business matrix and the absence of effects.
