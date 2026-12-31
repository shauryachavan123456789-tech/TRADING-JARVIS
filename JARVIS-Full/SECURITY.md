# Security

The public EA is a separate example. Its source is visible to anyone who can access this repository. Simplifying a strategy does not prevent hacking. Private code stays private by being excluded entirely.

- Publish only this directory from a fresh repository. Never add a private project and delete it in a later commit. Earlier revisions may remain accessible.
- Keep broker credentials, tokens, trade history, .env files, presets and compiled binaries outside the repository. Review staged files before every push.
- Local programs with access to the shared MT5 files can read or forge telemetry. Treat it as untrusted display data. Never use this channel to authorize trades.
- Review custom source and dependencies before running them. Use a separate demo terminal. The bridge does not sandbox third-party code.
- To clear old telemetry after stopping the EA, remove only its JarvisPublic_CHANNEL.csv file from %APPDATA%\MetaQuotes\Terminal\Common\Files.
- Report sensitive issues privately to the maintainer using GitHub private vulnerability reporting if enabled. Do not post credentials or private logs in issues.
