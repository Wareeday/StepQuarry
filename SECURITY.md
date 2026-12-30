# Security policy

Use GitHub private vulnerability reporting under Security if available. Otherwise open a minimal issue requesting a private contact channel without sensitive details. Include versions and sanitized reproduction steps privately. Only the current candidate is under active development.

Run trusted workflows only. Python plugins, workflow code and subprocesses can access host resources. Tool policies govern calls routed through Context. They do not sandbox arbitrary code, nested framework operations or network access. Restrict credentials and egress independently. Keep plugins pinned and explicitly allowlisted. Review tool arguments before approving.

Run inputs, step arguments, results, actor labels and local artifacts may contain sensitive data. They are stored in plaintext. Use encrypted storage, restrictive filesystem permissions, authenticated backups and a retention policy. Supply secrets through scoped clients. The optional HTTP demo grants full operator access with one bearer token. It has no tenant isolation. Use private networking and upstream TLS, rate limits and body limits. The journal is mutable by database administrators.
