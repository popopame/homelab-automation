# Architecture

`homelab-automation` is implementation-only. Public role defaults expose stable
interfaces; a separate live repository owns inventory, encrypted variables,
identifiers, state and runbooks.

```text
homelab-live/
├── automation/                 pinned submodule
├── inventory/
│   ├── hosts.yml
│   ├── group_vars/all/main.yml
│   ├── group_vars/all/vault.yml
│   └── host_vars/homelab.yml
├── tofu/live/
├── docs/private/
├── ansible.cfg
└── Makefile
```

Ansible roles consume values such as `homelab_host_ip`, `frigate_cameras`,
`wireguard_peers` and role-specific credential inputs. The public defaults use
empty arrays or required-variable assertions; live inventory overrides them.

OpenTofu modules own reusable provider requirements, encryption-compatible
patterns, least-privilege IAM rules and lifecycle policy. Live roots own names,
zones, IDs, imports, inputs and state. Moving an existing resource into a module
requires explicit `moved` blocks so the migration changes state addresses, not
infrastructure.
