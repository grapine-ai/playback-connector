# Security policy

The connector runs inside your environment, next to your code and secrets, so we treat its security as a priority.

**Report a vulnerability:** email **security@grapine.ai** with a description and steps to reproduce. Please do not open a
public issue for a security problem. We aim to acknowledge a report within 3 working days.

**What the connector can and cannot do** (see also [DATA_WE_RECEIVE.md](DATA_WE_RECEIVE.md)):

- It only makes outbound HTTPS requests to the server you give it. Nothing connects in.
- It only runs the eval configs you named with `--config`. A job carries a config name and validated labels and
  settings; it never carries code or file paths, and values are checked so they cannot become command-line options.
- It never uses a shell.
