#!/bin/sh

set -eu

LC_ALL=C
LANG=C
export LC_ALL LANG

if [ "$#" -ne 2 ]; then
	echo "usage: $0 VERSION OUTPUT_DIR" >&2
	exit 2
fi

if [ "$(uname -s)" != Linux ] || ! command -v dpkg-deb >/dev/null 2>&1; then
	echo "Debian packages must be built on Linux with dpkg-deb" >&2
	exit 1
fi

version=$1
output_dir=$2
repo_dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
pg_config_name=${PG_CONFIG:-pg_config}
case "$pg_config_name" in
	*/*)
		pg_config_path=$pg_config_name
		;;
	*)
		pg_config_path=$(command -v "$pg_config_name" || true)
		;;
esac
architecture=$(dpkg --print-architecture)
package_name=postgresql-16-pgvector-hypo
package_version="${version}-1"
sql_file="pgvector_hypo--${version}.sql"
temporary_dir=$(mktemp -d "${TMPDIR:-/tmp}/pgvector-hypo-deb.XXXXXX")
package_root="$temporary_dir/root"

cleanup()
{
	rm -rf "$temporary_dir"
}
trap cleanup EXIT HUP INT TERM

if [ -z "$pg_config_path" ] || [ ! -x "$pg_config_path" ]; then
	echo "PG_CONFIG must identify a PostgreSQL 16 installation" >&2
	exit 1
fi

case "$("$pg_config_path" --version)" in
	*" 16".*)
		;;
	*)
		echo "Debian releases currently target PostgreSQL 16" >&2
		exit 1
		;;
esac

control_version=$(sed -n \
	"s/^default_version = '\\([^']*\\)'/\\1/p" \
	"$repo_dir/pgvector_hypo.control")
if [ "$version" != "$control_version" ]; then
	echo "package version ${version} does not match extension version ${control_version}" >&2
	exit 1
fi

make -C "$repo_dir" PG_CONFIG="$pg_config_path"

pkglibdir=$("$pg_config_path" --pkglibdir)
extension_dir=$("$pg_config_path" --sharedir)/extension
library_target="$package_root$pkglibdir"
extension_target="$package_root$extension_dir"
documentation_target="$package_root/usr/share/doc/$package_name"

mkdir -p \
	"$package_root/DEBIAN" "$library_target" "$extension_target" \
	"$documentation_target" "$output_dir"

install -m 755 "$repo_dir/pgvector_hypo.so" "$library_target/"
install -m 644 "$repo_dir/pgvector_hypo.control" "$extension_target/"
install -m 644 "$repo_dir/sql/$sql_file" "$extension_target/"
install -m 644 "$repo_dir/LICENSE" "$documentation_target/copyright"
install -m 644 "$repo_dir/README.md" "$documentation_target/README.md"

cat >"$package_root/DEBIAN/control" <<EOF
Package: $package_name
Version: $package_version
Section: database
Priority: optional
Architecture: $architecture
Depends: postgresql-16, postgresql-16-pgvector (>= 0.8.0)
Maintainer: pgvector_hypo contributors
Homepage: https://github.com/varadfromeast/pgvector_hypo
Description: Hypothetical IVFFlat indexes for pgvector
 Test whether PostgreSQL would choose an IVFFlat index without building it.
 Hypothetical indexes are session-local and planning-only.
EOF

package_path="$output_dir/${package_name}_${package_version}_${architecture}.deb"
dpkg-deb --build --root-owner-group "$package_root" "$package_path"

(
	cd "$output_dir"
	sha256sum "$(basename "$package_path")" \
		>"$(basename "$package_path").sha256"
)

printf '%s\n' "$package_path"
