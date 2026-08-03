# Migration audit

The exhaustive source-path classification is retained in the private live
repository so private filenames are not disclosed here.

The public tree contains role implementation after replacing live addresses,
camera definitions, device allowlists, WireGuard peers, provider IDs, account
identities, messaging allowlists and the Hermes persona with public inputs.
Private-only material includes inventory, group/host vars, vault, state, live
OpenTofu roots, MCP/Codex configuration, security findings and recovery docs.
Caches, state backups in public scope, bytecode and local runtime markers are
hygiene exclusions.

Values parameterized during the split include:

- every published/bound host address through `homelab_host_ip`;
- `frigate_cameras`, `focus_clients`, `wireguard_peers` and WireGuard keys;
- ACME email/token, live domains and route inputs;
- Discord IDs, email allowlists, mailbox configuration and Hermes persona;
- backup repository/bucket names and all cloud application/project IDs;
- Securo banking application ID and all role credential interfaces.
