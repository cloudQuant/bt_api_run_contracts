# bt-api-run-contracts

Pure-data run configuration, supervision and identity contracts for the
`bt_api` family. This repository was split out of `bt_api_runtime/contracts/`
in iteration 77; it is now the single owner of the contract types consumed by
`bt_api_runtime`, `bt_api_py` and (by schema reference only) `backtrader`.

Runtime dependency surface remains PyYAML plus the Python standard library.
Version 0.3.0 removes `BacktraderIdentityReader`; identity file reading is owned
by `bt_api_runtime.strategy_state.RuntimeIdentityReader`. This package defines
only the unique IdentityRead, IdentityState, UnitIdentity and reader protocol;
it has no Backtrader or Runtime import dependency.

**Naming**: repository, distribution and Python package are all plural
(`bt_api_run_contracts` / `bt-api-run-contracts`). Version `0.2.0` started this
repository; `0.3.0` is the current local candidate. The versioned wire schema string `bt_api_run_contract.control/v1`
is deliberately unchanged: it is a file-format identifier, not a package name,
and renaming it would break rolling compatibility with existing control files.
The historical 0.1.x wheel records below refer to the previous singular
package name and are kept as evidence.

## Current 0.3.0 installation and verification

Requires Python `>=3.11` and `PyYAML>=6.0,<7` (plus the Python standard
library). Inline type annotations are exported via PEP 561 (`py.typed`), and
importing `bt_api_run_contracts` never imports `backtrader` or
`bt_api_runtime`.

Run the source test suite and standalone out-of-tree wheel verification locally:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONPATH=src python3 -m pytest -q
python3 scripts/verify_package.py
```

Contract modules owned by `0.3.0`:

- **Run configuration (`schema_version` 1 & 2)** — `parse_config`, `resolve_plan`, `validate_plan` (`MAX_CONFIG_BYTES = 64 KiB`).
- **Runtime supervision configuration (`bt_api_runtime/v1`)** — `parse_runtime_config`, `parse_runtime_config_file` (`MAX_RUNTIME_CONFIG_BYTES = 256 KiB`), `HTTP_JSON_LOOPBACK_BINDS` (`127.0.0.1`, `::1`), `UnitConfig.from_mapping`, `ValidatedRuntimeConfig.from_mapping`.
- **Control plane (`bt_api_run_contract.control/v1`) & supervision ledger** — `parse_control_request`, `ControlRequest`, `RuntimeCommand`, `CommandOutcome`, `RuntimeEvent`, `ALL_TARGET_COMMAND_ACTIONS`.
- **Unit lifecycle, stop summary (`bt_api_run_summary/v1`) & identity** — `FinalSummary`, `validate_final_summary`, `summarize_stop_state`, `derive_stop_conclusion`, `classify_unit_state`, `UnitIdentity`, `IdentityRead`, `IdentityReader`.

---

## Historical record (pre-split, singular package name)

The former in-tree build root at `bt_api_runtime/contracts` built the
`bt_api_run_contract` package. It had two explicitly versioned YAML schemas and
depended at runtime only on PyYAML and the Python standard library. Package
metadata was version `0.1.6` for that source candidate; it was not a release.

The 0.1.2 wheel was built and tested from separate target directories on
Python 3.8 and 3.11 (47 tests each). The target checks used the existing
interpreter environments and are not isolated dependency or release validation.
Wheel SHA-256: `4cda8c352accda36321207c0c7bc642d9d80c105e1cedf4da9a4f6d5a5f4b27c`.

The subsequent 0.1.3 wheel adds v2 static route resolution. Installed-target
contract checks passed 56 tests each on Python 3.8 and 3.11; the environments
were not isolated dependency or release checks. Wheel SHA-256:
`498dfddebd85cb9b7ff4f32c44da0b35a8b0da82e3a559ad3e4ee31ccf0859d1`.

The 0.1.4 wheel updates the parser documentation; installed-target checks
passed 56 tests each on Python 3.8 and 3.11 using existing interpreter
environments. Wheel SHA-256:
`bf02fec88e160c05e528b9c1fee6ef939e37ae3ed10dce3186bc716f18bf0ab9`.

The 0.1.5 source candidate rejects every Unicode `Cc` control character in
bounded strategy-parameter strings and nested mapping keys, while retaining
ordinary non-ASCII text. The Python 3.11.5 source contract suite passed 57
tests. No 0.1.5 wheel or release is claimed.

The 0.1.6 source candidate adds the iteration-66 `bt_api_runtime/v1` supervision
contract: unit-state vocabulary and transitions, command/event shapes, finite
result codes, and a strict runtime-configuration parser. The combined contract
suite passed 109 tests on Python 3.11.8.

A local 0.1.6 wheel was built on 2026-11-15 on macOS 27.2.1 arm64 with CPython
3.11.8, offline and without dependencies or build isolation (note: pre-split
`0.1.x` builds in `bt_api_runtime/contracts` used the singular distribution/import
name `bt_api_run_contract`; the snippet below was mechanically pluralized during
the iteration-77 repository split):

```bash
python3 -m pip wheel . --no-index --no-deps --no-build-isolation -w "$WHEELS"
python3 -m pip install --no-index --no-deps --target "$TARGET" \
  "$WHEELS/bt_api_run_contracts-0.1.6-py3-none-any.whl"
PYTHONPATH="$TARGET" python3 -m pytest . -q -p no:cacheprovider
```

`bt_api_run_contracts-0.1.6-py3-none-any.whl` is 32,398 bytes with SHA-256
`02011b3af46735af68c43c3d303f696ad8d751242e2a72afa0ca42a0188505ef` for this build.
The tests were copied to a temporary directory without the in-tree `conftest.py`
so the wheel supplied the package; all 109 tests passed. This is a
local macOS `--target` packaging check only: it is not an isolated environment,
a dependency-resolution check, a release, or proof of Windows/Ubuntu support.
No release is claimed.

Schema version 1 accepts `paper` and `live` configuration documents. The
`mode` and `environment` must match. The names `replay` and `shadow` are
recognized as deferred modes; parsing either raises `RunConfigError` with code
`mode_deferred` and never returns a run configuration. This package does not
run a strategy or implement any mode.

Example:

```yaml
schema_version: 1
mode: paper
environment: paper
references:
  strategy: strategy/intraday_v1
  provider: provider/binance_usdm
  endpoint: endpoint/binance_paper
  account: account/paper_primary
  credential: credential/paper_trading
  scope: scope/usdm_paper_orders
plugins:
  trade_logger: true
  metrics: false
```

Reference values are symbolic identifiers, not Python import paths, endpoint
URLs, account data, or credentials. Parsing does not establish that a
reference exists, is trustworthy, matches the selected provider, or grants any
permission. A later trusted registry/authority must validate every reference
and the requested scope. Plugin identifiers are also symbolic registry keys;
this parser checks their shape and strict YAML boolean values but does not
resolve or import plugins.

Reference spelling alone cannot distinguish an identifier from secret material.
Deployments must use opaque identifiers, prohibit secret values in config, and
validate references with a trusted registry; object representations omit them.
Validated data is not a provenance seal or authorization, even if constructed
directly. An undeclared plugin lookup raises instead of silently returning off.

The contracts package also provides a minimal in-memory route-binding
candidate. Deployment code may explicitly construct `TrustedRoute` values from
an `Environment` and a complete `References` bundle, place a non-empty tuple in
`TrustedRegistry`, then call `resolve_plan(config, registry)`. Multiple accounts
and scopes may share a provider/environment. The complete six-reference bundle
must be unique. Resolution checks the explicit environment and all six
references as one binding; it does not infer an environment from identifier
spelling or fall back to another route. A registry rejects reuse of endpoint,
account, credential, or scope reference identifiers across paper and live;
provider and strategy identifiers may be shared. Missing, cross-environment,
duplicate, and mismatched bindings fail with fixed, value-free errors. The
returned tuple-backed `ResolvedPlan` contains only mode, environment, and
symbolic references; credential references remain identifiers, not credential
values. Ordinary direct construction is disabled. Call
`validate_plan(plan, config, registry)` immediately before consuming the static
result. The guard runs the complete resolver again, including the enabled
plugin rejection, then compares mode, environment, and all six references.

`TrustedRoute` and `TrustedRegistry` are tuple-backed values and record the
deployment caller's trust assertion; their types do not establish provenance or
authority. Their `References` views are fresh immutable copies. `resolve_plan`
and `validate_plan(plan, config, registry)` perform static reference matching
only. They grant no order permission and do not import or call strategies,
providers, credential sources, endpoints, factories, or plugins. Any enabled
plugin currently fails with `plugin_resolution_deferred`; plugin registration,
availability, and dependency checks remain a separate fail-closed design.
Disabled plugin declarations are not copied into `ResolvedPlan`.

## Schema version 2 source candidate

`parse_config` is the single parser owner and dispatches on the explicit
`schema_version`. `SCHEMA_VERSION` remains `1` for compatibility;
`SCHEMA_V2_VERSION` is `2`. Version 1 keeps its existing parser result,
reference model, plugin behavior, and resolver tuple.

Version 2 returns a separate frozen `ValidatedRunConfigV2` DTO. Its
`ReferencesV2` has nine field-typed symbolic identifiers: the existing
`strategy`, `provider`, `endpoint`, `account`, `credential`, and `scope`, plus
`product`, `data_source`, and `clock`.

```yaml
schema_version: 2
mode: paper
environment: paper
references:
  strategy: strategy/intraday_v2
  provider: provider/binance_usdm
  endpoint: endpoint/binance_paper
  account: account/paper_primary
  credential: credential/paper_trading
  scope: scope/usdm_paper_orders
  product: product/binance_usdm
  data_source: data_source/market_feed
  clock: clock/exchange_utc
plugins:
  gateway: true
  risk: false
  monitor: true
  execution: false
  runtime: true
strategy_parameters:
  window: 20
  threshold: 0.5
  use_filter: true
requested_capabilities:
  - market.read
  - account.read
  - orders.paper.write
```

Paper and live require the matching `environment`. The parser recognizes
`replay` and `shadow`, then rejects them with `mode_deferred`; those modes do
not produce a DTO. The same `resolve_plan` and `validate_plan` entries dispatch
by exact DTO type. Version 1 keeps its original six-reference
`TrustedRoute`/`TrustedRegistry` and eight-item `ResolvedPlan` tuple. Version 2
uses separate `TrustedRouteV2`, `TrustedRegistryV2`, and `ResolvedPlanV2`
types; its route binds the environment and all nine references as one exact
bundle. Fields are never combined across routes.

Deployment code owns each V2 route's `available_capabilities` and
`strategy_parameter_contract` tuples; they accept plain data only and never
call configuration-provided functions. `market.read` and `account.read`
requests must be a subset of the exact route's declarations. Any
`orders.*.write` request is `capability_resolution_deferred`, even if declared
on that route. A resulting plan is only a static match and is not a permit;
this runtime has no V2 write execution path. Enabled plugins remain
`plugin_resolution_deferred`. V1 and V2 registries, configs, and plans cannot
be mixed.

`plugins` is required and retains at most 64 named boolean switches with the
version-1 plugin-name grammar, including the gateway, risk, monitor, execution,
and runtime component names used by the candidate. Enabled switches are
preserved in the DTO; parsing does not load, resolve, or authorize a plugin.

`strategy_parameters` is a mapping with at most 64 Python identifier names of
at most 64 characters and 128 UTF-8 bytes (including normal mixed-case
identifiers; Python keywords are rejected).
Values may be YAML null, booleans, signed 32-bit integers, finite floats with
absolute value at most `1e12`, strings of at most 256 characters and 512 UTF-8
bytes, lists, or string-keyed mappings. Strings may be empty; control
characters are rejected. Each nested list or mapping has at most 64 entries,
the value tree is at most 8 levels deep and contains at most 512 scalar and
container nodes, and nested keys use the same string length/byte bounds. The
parser converts lists and maps to the immutable `StrategyParameterList` and
`StrategyParameterMap` wrappers, sorts mapping entries, and rejects non-finite
floats or other Python objects such as dates. These structural bounds do not
replace validation by a strategy's parameter descriptor. The DTO and nested
wrappers omit parameter values from their representations.

The V2 route contract is a sorted tuple of `(name, kind, required)` entries,
where `kind` is one of `null`, `bool`, `int`, `float`, `str`, `list`, or
`map`. It rejects missing required names, unknown names, and top-level type
mismatches using exact Python types (`bool` does not satisfy `int`). List/map
contracts check only the top-level immutable wrapper type; their nested values
are recursively copied and receive the parser's structural validation, not
per-field strategy descriptor validation. No V2 strategy adapter is
implemented. Do not pass immutable wrappers or this static plan to strategy
execution.

Call `ValidatedRunConfigV2.strategy_parameters_dict()` or a nested wrapper's
`to_python()` for fresh ordinary dictionaries and lists at a separately
reviewed adapter boundary.

`requested_capabilities` is a unique list of at most four values from
`market.read`, `account.read`, `orders.paper.write`, and
`orders.live.write`. A paper config cannot request live writes; a live config
cannot request paper writes. This field records a request only. Reads are
checked against static route declarations; writes remain deferred and are
never returned in a plan. No version-2 execution path is implemented.

Version 2 uses the same UTF-8 input bound (64 KiB), YAML event bound (8,192),
and collection-depth bound (32) as version 1. Duplicate keys, aliases,
anchors, tags, multiple documents, and unknown fields remain rejected. The
parser consumes only caller-provided text or bytes; it does not read files,
environment variables, or network services and does not import or execute a
strategy, provider, plugin, or factory. V1 plugin fields and old schema-v4 or
local-simulation fields are not migrated into version 2.

Both registries contain symbolic strings only; they have no authoritative
account, endpoint, credential, provider, product, data-source, clock, or
strategy objects whose identities they could verify. Cross-environment
reference separation checks identifier reuse, not the real-world meaning or
safety of those identifiers. Environment identity, credential custody,
provider compatibility, and order permission remain unverified and require a
separate authoritative deployment contract.

Python object mechanics are not a security boundary. `ResolvedPlan` and
`ResolvedPlanV2` are non-authoritative data results; their ordinary
constructors are disabled and callers must recheck with
`validate_plan(plan, config, registry)` against the current injected registry
before consuming one. This proves only a static symbolic match and rechecks
the enabled-plugin gate, capability subset, and V2 top-level parameter
contract.

`parse_config` only accepts caller-provided `str` or UTF-8 `bytes`. It performs
no file access, network access, provider import, strategy import, or execution.
It rejects unknown fields, duplicate mapping keys, aliases/anchors, multiple
documents, custom YAML tags, invalid UTF-8, and inputs beyond fixed size and
complexity limits. Diagnostics contain fixed safe messages and never include
the source text or rejected values. Schema-v4 documents are rejected; there is
no automatic legacy `paper` mapping.

The returned `ValidatedRunConfig` and all nested values are immutable. It is a
pure-data candidate, not an authorized or resolved execution plan. This source
package and its fake/boundary tests do not establish an isolated consumer with
complete dependency resolution, provider integration, external paper-account
acceptance, or live-write authorization.

Run the focused tests from this directory with:

```powershell
python -m pytest -q
```

The public import name is `bt_api_run_contracts` from both the source tree and
an installed wheel:

```python
from bt_api_run_contracts import parse_config

config = parse_config(yaml_bytes_or_text)
```
