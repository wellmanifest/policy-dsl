# Policy DSL Standard 1

Status: experimental normative specification

Canonical identifier: `wellmanifest.policy/v1`

Compatibility alias: `policy-sh@1`

Canonical media type: `application/vnd.wellmanifest.policy`

The key words MUST, MUST NOT, REQUIRED, SHOULD, SHOULD NOT and MAY are
normative when written in uppercase.

## 1. Identity and versioning

Policy DSL is an inert language for repository and process policy. The
language major is `1`; it changes only when syntax or semantics become
incompatible. `VERSION` inside a document is the revision of that consuming
document or profile. Therefore `CONTRIBUTING VERSION 13`, `policy-sh@1` and
`wellmanifest.policy/v1` are compatible identities at different layers, not
three competing revisions of one contract.

The historical `policy-sh@1` name remains a compatibility alias for runtimes.
It MUST NOT imply that Policy DSL is shell, that actions are commands, or that
parsing grants permission to execute them.

## 2. Processing model

A conforming consumer performs these stages in order:

1. read UTF-8 text without execution;
2. parse the complete grammar in `policy-dsl.ebnf`;
3. normalize all expressions and actions to Policy IR;
4. validate the closed `policy-ir.schema.json` contract;
5. evaluate descriptive conditions from an explicit input context;
6. send any proposed effect to an independently governed POA process.

Policy text and Policy IR are declarative data. Neither is an authority token.
Unknown syntax, fields, operators, action shapes and unresolved symbols MUST be
rejected. A consumer MUST NOT use `eval`, a shell parser or host-language
expression semantics as a substitute for this pipeline.

## 3. Documents and rules

Every document declares `DOCUMENT`, integer `VERSION` and `MODE`; `LANGUAGE`,
`PURPOSE` and `POLICY` are optional metadata. A rule has a stable identifier,
one `WHEN` expression, zero or more typed `DO`, `FORBID` and `ASSERT` clauses,
and optional `NEXT` targets. `TYPE REQUIRED` is the default. `TYPE FORBIDDEN`
describes a blocking policy rule and does not turn its payload into executable
code.

An action consists of an uppercase opcode, an optional typed payload and an
optional typed guard. `action` is the Policy DSL v1 compatibility name for an
inert policy directive, including a possible effect proposal. It MUST NOT be
interpreted as an observed event, an agent task, a task run or a billable agent
operation. Adjacent payload expressions form a `sequence` node; their source is
never stored as an opaque command string. An implementation MAY map domain
opcodes to capabilities only after separate authorization.
Legacy predicate-style conditions with adjacent terms are normalized to the
same typed `sequence` node; consumers MUST resolve that predicate explicitly
and MUST reject it when no domain binding exists.

`STATE` and `TRANSITION A -> B WHEN ...` describe a state graph. Declaring a
transition does not authorize the transition. A consumer MUST independently
verify its input, policy, current state and authority.

### 3.1 Domain vocabulary boundary

The Policy IR property `actions` and the node marker `kind: action` are stable
v1 compatibility names for typed policy directives. They MUST NOT be treated
as a commercial usage meter or as proof that an external effect occurred.
Profiles SHOULD call these values *policy directives* in user-facing
documentation while preserving the v1 JSON field names.

Digital-twin profiles SHOULD use the following distinct terms:

- `EVENT`: an observed or emitted fact;
- `TASK`: a goal or work item;
- `TASK_RUN`: one bounded execution attempt of a task or process;
- `AGENT_OPERATION`: one metered unit of agent work inside a run;
- `EFFECT`: an externally observable state change behind separate authority.

An event occurs, a task is assigned, a task run is executed, an agent operation
is performed and an effect is authorized. A profile MUST NOT use `ACTION` for
both a Policy IR directive and an `AGENT_OPERATION` usage counter.

### 3.2 Markdown carrier

A Markdown carrier such as `CONTRIBUTING.md` MAY distribute one policy
document across fenced code blocks. The selector is deterministic and
classifies every fence whose info string is exactly `dsl`, in source order:

1. a fence whose first statement is `DOCUMENT <...>` with angle-bracket
   placeholder metadata is an illustration and is ignored;
2. a fence whose first statement is a concrete `DOCUMENT <symbol>` header is:
   - an independent embedded document when it declares only external `SCHEMA`
     identities other than `wellmanifest.policy/v1`, `wellmanifest.policy/v1.1`
     or `policy-sh@1`; it is ignored;
   - rejected with `POLICY-SYNTAX-001` if it mixes Policy DSL and external
     `SCHEMA` declarations, or if a Policy DSL header was already selected;
   - otherwise the Policy DSL header, which is selected;
3. a fence whose first statement starts a registered independent record kind is
   ignored. The closed registry for Policy DSL 1 contains `DECISION`
   (`new-project` decision records); extending it is a specification change;
4. a fence whose first statement begins with `RULE`, `STATE`, `STATES`,
   `TRANSITION`, `TEMPLATE`, `SCOPE`, `ENV_FILE`, `VARIABLE`, `SECRET` or
   `ASSERT`, or is a top-level `symbol = expression` / `symbol IN list`
   binding, is selected after the header. The same fence before the header MUST
   be rejected;
5. any other non-empty `dsl` fence MUST be rejected with `POLICY-SYNTAX-001`;
6. selected fences are concatenated in source order and the complete result is
   parsed.

Other Markdown, `bash` fences and independent DSL documents MUST NOT be
interpreted as Policy DSL. Once a fence is selected, every statement in it is
normative and a parse failure MUST NOT be silently skipped. A consumer MUST NOT
silently drop a `dsl` fence that it cannot classify: normative-looking text
that is not Policy DSL either becomes a Policy DSL rule or moves to a non-`dsl`
fence such as `text`.

### 3.3 Compact constructs and deterministic desugaring

To eliminate rule and state-graph bloat while keeping `policy-ir.schema.json`
(`wellmanifest.policy/ir/v1`) closed and unchanged, Policy DSL v1 provides four
compile-time desugaring constructs:

1. **Batch state declarations (`STATES [S1, S2, ...]`)**: expands in source
   order to individual entries in `ir["states"]`.
2. **State-set transitions (`TRANSITION [S1, S2, ...] -> TARGET [WHEN ...]`)**:
   expands in source order to one `ir["transitions"]` edge per source state
   with an identical `to` state and normalized `condition`.
3. **Scoped guard blocks (`SCOPE WHEN <guard> ... END`)**: wraps one or more
   `RULE` or `TRANSITION` statements. Each nested rule's condition is normalized
   to `{"node": "binary", "operator": "AND", "left": <guard>, "right": <inner>}`.
   Each nested transition's condition is `<guard>` when the transition omits
   `WHEN`, or `AND(<guard>, <inner>)` when `WHEN` is present.
4. **Directive templates (`TEMPLATE <ID> ... END` and `DO APPLY_TEMPLATE <ID>`)**:
   declares a reusable bundle of `DO`, `FORBID`, `ASSERT` and optional `NEXT`
   clauses. When a `RULE` invokes `DO APPLY_TEMPLATE <ID>` (without a payload
   guard), the parser splices the template's `actions`, `forbidden`, and
   `assertions` in place, and adopts the template's `next` targets unless the
   rule declares its own explicit `NEXT`. Referencing an undeclared or duplicate
   template MUST fail with `POLICY-SEMANTIC-001`.

### 3.4 Backward-compatible v1.1 extensions (declarative blocks and registry operators)

Documents that use only v1 constructs continue to emit the closed
`wellmanifest.policy/ir/v1` contract (`schemas/policy-ir.schema.json`) without
any structural change. When a document uses any v1.1 construct below, the
parser emits the closed `wellmanifest.policy/ir/v1.1` contract
(`schemas/policy-ir.v1_1.schema.json`):

1. **Typed declarative blocks (`SOURCE`, `PROJECTION`, `PROFILE`, `DEFAULTS ... END`)**:
   declare structured source/target configurations using `KEY [: TYPE] = expr`
   fields inside `... END` delimiters (avoiding `{PLACEHOLDER}` collisions).
   Empty blocks, duplicate `(kind, id)` pairs, duplicate field names within a
   block, unknown field types, and concrete literal/list values that mismatch
   the declared `TYPE` (`BOOLEAN`, `INTEGER`, `NUMBER`, `STRING`/`URL`/`PATH`,
   `LIST`) MUST fail closed (`POLICY-SYNTAX-001` / `POLICY-SEMANTIC-001`).
   Symbolic expressions remain validated after explicit consumer binding.
2. **Named directive arguments**: `DO` and `FORBID` clauses MAY pass
   `KEY = expr` pairs (e.g., `DO INCLUDE TARGET = POA_MENU_V1 APPROVAL = "none"`),
   represented as `binary` `=` nodes inside the directive payload. Repeating the
   same bare uppercase key within a single directive MUST fail with
   `POLICY-SEMANTIC-001`.
3. **`NULL` literal and deterministic match operators**: `NULL` / `null` maps to
   `{"node": "null"}`. Precedence tier 2 adds `STARTS_WITH`, `ENDS_WITH`,
   `GLOB`, and `SUBSET` (non-backtracking string prefix/suffix/glob and list
   subset checks — never arbitrary regexes or `eval`).
4. **Closed pure built-in functions (`COUNT`, `UNIQUE`, `HAS_FIELDS`, `ALL_HAVE`, `LEN`)**:
   map to `{"node": "call", "function": <name>, "args": [...]}` with 1..8
   arguments. Any undeclared function call MUST fail with `POLICY-SYNTAX-001`.

The `wellmanifest/registry` domain pack (`POLICY "wellmanifest.registry/policy/v1"`)
is a conforming v1.1 consumer profile. It binds domain opcodes
(`INCLUDE`, `APPLY_PROFILE`, `SET`, `REQUIRE`, `RECORD`, `NORMALIZE_EFFECTS`)
and projection lifecycle fields (`REFRESH`, `TTL`, `ALSO_EMIT`, `SORT_BY`) with
sidecar digests (`sourceDigests`, `sourceFingerprint`). Even when resolved
dynamically on source or TTL drift, compiled registry projections remain inert
catalog data (`grants_execution_authority: false`); consumers MUST NOT create
ad-hoc parallel rule languages to bypass this profile or grant execution/merge
authority directly from Policy DSL text.

## 4. Expressions

The portable scalar types are string, integer, number and boolean. Symbols and
`{PLACEHOLDER}` values are references resolved by the consumer's explicit
context. There is no ambient lookup and no implicit scalar coercion.

Operators, from highest to lowest precedence, are:

| Precedence | Operators | Meaning |
| --- | --- | --- |
| 7 | unary `NOT`, unary `-` | boolean negation, numeric negation |
| 6 | `*`, `/`, `%` | arithmetic |
| 5 | `+`, `-` | arithmetic |
| 4 | `<`, `<=`, `>`, `>=` | ordered comparison |
| 3 | `=`, `!=` | equality |
| 2 | `IN` | membership |
| 1 | `AND`, `OR` | short-circuit boolean operations |

Parentheses override precedence. Lists preserve order. A parser MUST produce
the typed recursive nodes defined by Policy IR and MUST NOT preserve an
expression only as unparsed text.

## 5. Environment composition

`ENV_FILE`, `VARIABLE` and `SECRET` declarations are a compatibility surface
for existing `wellmanifest.new-project.contributing` documents. A Policy DSL
parser records them as typed environment bindings but MUST NOT interpret them
as shell declarations.

New portable constant sets SHOULD use `wellmanifest.env` and its normative
ABNF, layering and evaluator. Integration follows this boundary:

```text
Env DSL files --validate/evaluate--> inert typed context
                                           |
Policy DSL --parse--> Policy IR -----------+--> condition evaluation
                                                    |
                                                    v
                                      POA request/plan boundary
```

Secrets MUST remain outside Env DSL and Policy DSL values. A `SECRET`
compatibility declaration identifies a required name and redaction duty; its
value is supplied through a separately governed secret provider.

### 5.1 Closed business-decision profiles

A domain profile MAY evaluate Policy IR against an explicit context and emit a
separate closed decision object. The decision remains inert: it MUST NOT charge
a card, apply a discount, mutate an account, call a remote service or grant
effect authority. An effectful backend MAY consume the decision only through
its independently governed authorization boundary.

When several consumers need the same rule, they SHOULD consume one versioned
decision contract rather than reimplementing eligibility, sanitization or
presentation guards in backend, frontend and legacy code. The reference
`profiles/sales` package demonstrates this pattern for promotion eligibility
and digital-twin operation packages.

## 6. LLM generation and POA

`policy-dsl-candidate.v1.gbnf` is a generation projection, not the canonical
text grammar. A model MAY generate only output accepted by both that GBNF and
the closed Policy IR Schema. Its action vocabulary is limited to `REQUIRE`,
`ALLOW`, `REPORT`, `VALIDATE` and `RECORD`. The grammar cannot emit arbitrary
fields, execution envelopes, credentials, approval evidence or shell actions.

The model has `propose-only` authority. A generated candidate MUST be parsed,
schema-validated, checked against policy and then bound to the POA request and
plan contracts. Only a protected POA controller may turn an approved plan into
an execution envelope. MCP MAY transport schemas, candidates and diagnostics,
but MCP transport never widens model authority and is not part of Policy DSL
semantics.

For interactive generation, a server SHOULD expose:

- the exact Policy IR Schema and candidate GBNF;
- a validation operation returning stable diagnostics;
- a parse/normalize operation returning Policy IR;
- POA inspect/plan operations separately from any command operation.

## 7. Conformance and alternative runtimes

An implementation conforms when it accepts every `conformance.valid` fixture,
rejects every `conformance.invalid` fixture with a stable code, and produces
structurally equal Policy IR after canonical JSON serialization. Implementers
in Python, TypeScript, Rust or another language use the same EBNF, closed
Schema, fixtures and manifest digests. Parser libraries such as Lark, TatSu,
textX, pest, nom, Ohm, nearley or ANTLR are implementation choices; none may
change the language contract.

The reference Python checker has no runtime dependencies. It validates and
normalizes Policy DSL; it deliberately has no executor.

## 8. Diagnostics

- `POLICY-SYNTAX-001`: bytes, tokens or statement order violate the grammar;
- `POLICY-SEMANTIC-001`: identity, uniqueness, references or typed structure
  violate Policy DSL semantics;
- `POLICY-SECURITY-001`: executable interpolation, shell syntax, secret value
  or candidate authority field crosses the inert boundary.

Tools MAY add locations and details but MUST NOT change a code's meaning
within Policy DSL major version 1.

## 9. Application profiles

An application profile MAY define domain symbols, explicit input context,
opcode meanings and a descriptive decision projection over Policy IR. A
profile MUST preserve the inert processing and POA boundaries of this
standard. Profile evaluation cannot grant checkout, payment, entitlement,
filesystem, network or other effect authority.

Profiles MUST distinguish observed events, assigned tasks, task runs, metered
work units and proposed external effects when those concepts exist in the
domain. For digital-twin metering, `AGENT_OPERATION` is the recommended name
for a billable operation; the Policy IR node kind `action` remains an inert
policy directive. Non-normative vocabulary and the Subactor sales example are
provided in `docs/DOMAIN_VOCABULARY.md` and `profiles/sales/README.md`.

A frontend or legacy adapter MAY consume a profile decision for consistent
presentation, but a client-side decision MUST NOT replace authoritative server
validation. Unknown profile opcodes or conflicting decision records MUST be
rejected rather than resolved by last-writer-wins behavior.

