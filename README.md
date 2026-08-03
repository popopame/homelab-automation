# Homelab Automation

Reusable Ansible automation and OpenTofu modules for a containerized homelab.
This repository intentionally contains no production inventory, infrastructure
identifiers, state, secrets, private personas, or operational findings.

No software license has been selected. All rights remain reserved until the
owner explicitly chooses one.

## Layout

- `roles/` — reusable Ansible roles.
- `playbooks/` — base and service orchestration.
- `inventory/example/` — documentation-only values using reserved examples.
- `tofu/modules/` — generic backup bucket, static website, and DNS modules.
- `scripts/check-public-safety` — index and identifier safety checks.

## Local validation

```sh
make check-public
make ansible-syntax
make tofu-fmt-check
```

The example inventory is deliberately non-deployable for roles that require
credentials. A private wrapper repository supplies live values using normal
Ansible variable precedence and pins this repository as `automation/`.

See [architecture](docs/ARCHITECTURE.md) and the
[migration audit](docs/MIGRATION-AUDIT.md).
