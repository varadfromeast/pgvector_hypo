#!/bin/sh

set -eu

LC_ALL=C
LANG=C
COPYFILE_DISABLE=1
export LC_ALL LANG COPYFILE_DISABLE

if [ "$#" -ne 2 ]; then
	echo "usage: $0 VERSION OUTPUT_DIR" >&2
	exit 2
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

if [ -z "$pg_config_path" ] || [ ! -x "$pg_config_path" ]; then
	echo "PG_CONFIG must identify a PostgreSQL 16 installation" >&2
	exit 1
fi

control_version=$(sed -n \
	"s/^default_version = '\\([^']*\\)'/\\1/p" \
	"$repo_dir/pgvector_hypo.control")
if [ "$version" != "$control_version" ]; then
	echo "package version ${version} does not match extension version ${control_version}" >&2
	exit 1
fi

postgres_version=$("$pg_config_path" --version)
case "$postgres_version" in
	*" 16".*)
		;;
	*)
		echo "binary releases currently target PostgreSQL 16; found: ${postgres_version}" >&2
		exit 1
		;;
esac

case "$(uname -s)" in
	Darwin)
		target_os=macos
		library_name=pgvector_hypo.dylib
		;;
	Linux)
		target_os=linux
		library_name=pgvector_hypo.so
		;;
	*)
		echo "unsupported release operating system: $(uname -s)" >&2
		exit 1
		;;
esac

case "$(uname -m)" in
	arm64|aarch64)
		target_arch=arm64
		;;
	x86_64|amd64)
		target_arch=x86_64
		;;
	*)
		echo "unsupported release CPU architecture: $(uname -m)" >&2
		exit 1
		;;
esac

package_name="pgvector_hypo-${version}-pg16-${target_os}-${target_arch}"
sql_file="pgvector_hypo--${version}.sql"
temporary_dir=$(mktemp -d "${TMPDIR:-/tmp}/pgvector-hypo-package.XXXXXX")
package_root="$temporary_dir/$package_name"

cleanup()
{
	rm -rf "$temporary_dir"
}
trap cleanup EXIT HUP INT TERM

mkdir -p "$output_dir" "$package_root/lib" "$package_root/share"

make -C "$repo_dir" PG_CONFIG="$pg_config_path"
if [ ! -f "$repo_dir/$library_name" ]; then
	echo "build did not produce $library_name" >&2
	exit 1
fi

install -m 755 "$repo_dir/$library_name" "$package_root/lib/$library_name"
install -m 755 \
	"$repo_dir/packaging/install-binary.sh" "$package_root/install.sh"
install -m 644 \
	"$repo_dir/pgvector_hypo.control" "$package_root/share/"
install -m 644 \
	"$repo_dir/sql/$sql_file" "$package_root/share/"
install -m 644 "$repo_dir/LICENSE" "$repo_dir/README.md" "$package_root/"

cat >"$package_root/PACKAGE-METADATA" <<EOF
PACKAGE_VERSION=$version
PG_MAJOR=16
TARGET_OS=$target_os
TARGET_ARCH=$target_arch
LIBRARY_NAME=$library_name
SQL_FILE=$sql_file
EOF

archive_path="$output_dir/$package_name.tar.gz"
tar -C "$temporary_dir" -czf "$archive_path" "$package_name"

if command -v sha256sum >/dev/null 2>&1; then
	(
		cd "$output_dir"
		sha256sum "$(basename "$archive_path")" \
			>"$(basename "$archive_path").sha256"
	)
else
	(
		cd "$output_dir"
		shasum -a 256 "$(basename "$archive_path")" \
			>"$(basename "$archive_path").sha256"
	)
fi

printf '%s\n' "$archive_path"
