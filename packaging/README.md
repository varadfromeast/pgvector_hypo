# Binary packages

Binary packages let users install `pgvector_hypo` without a C compiler or
PostgreSQL server headers. They remain specific to:

- PostgreSQL major version 16;
- the operating system and CPU architecture named in the artifact;
- pgvector 0.8.x installed for the same PostgreSQL installation.

The `v0.1.0` release workflow publishes Linux x86-64, Debian amd64, and macOS
Apple Silicon artifacts. Other operating systems and architectures use the
source installation until a matching runner and load test are added.

## Build an archive

```bash
PG_CONFIG=/path/to/postgresql-16/bin/pg_config \
  packaging/build-binary-package.sh 0.1.0 dist
```

The archive contains the compiled library, extension control and SQL files, and
an installer. The installer checks PostgreSQL, operating system, CPU
architecture, and the pgvector dependency before copying files.

Use `DESTDIR` to verify installation without changing the active PostgreSQL
installation:

```bash
tar -xzf dist/pgvector_hypo-*.tar.gz -C /tmp
DESTDIR=/tmp/package-root /tmp/pgvector_hypo-*/install.sh
```

## Build a Debian package

On Debian or Ubuntu:

```bash
PG_CONFIG=/usr/lib/postgresql/16/bin/pg_config \
  packaging/build-deb-package.sh 0.1.0 dist
```

The package follows the PGDG naming convention and depends on PostgreSQL 16 and
`postgresql-16-pgvector` 0.8.0 or newer.

## Release contract

Pushing a matching `vMAJOR.MINOR.PATCH` tag runs the binary-package workflow.
The workflow builds and verifies an archive on Linux and macOS, builds the
Debian package on Linux, publishes SHA-256 files, and creates the GitHub
release. The tag version must match `default_version` in
`pgvector_hypo.control`.
