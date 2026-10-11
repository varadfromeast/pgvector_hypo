#!/bin/sh

set -eu

package_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
metadata_file="$package_dir/PACKAGE-METADATA"

if [ ! -f "$metadata_file" ]; then
	echo "PACKAGE-METADATA is missing" >&2
	exit 1
fi

metadata_value()
{
	key=$1
	sed -n "s/^${key}=//p" "$metadata_file"
}

package_os=$(metadata_value TARGET_OS)
package_arch=$(metadata_value TARGET_ARCH)
package_pg_major=$(metadata_value PG_MAJOR)
library_name=$(metadata_value LIBRARY_NAME)
sql_file=$(metadata_value SQL_FILE)

case "$(uname -s)" in
	Darwin)
		current_os=macos
		;;
	Linux)
		current_os=linux
		;;
	*)
		echo "unsupported operating system: $(uname -s)" >&2
		exit 1
		;;
esac

case "$(uname -m)" in
	arm64|aarch64)
		current_arch=arm64
		;;
	x86_64|amd64)
		current_arch=x86_64
		;;
	*)
		echo "unsupported CPU architecture: $(uname -m)" >&2
		exit 1
		;;
esac

if [ "$current_os" != "$package_os" ] ||
	[ "$current_arch" != "$package_arch" ]; then
	echo "this package is for ${package_os}/${package_arch}, not ${current_os}/${current_arch}" >&2
	exit 1
fi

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
	echo "pg_config was not found; set PG_CONFIG to PostgreSQL 16's pg_config" >&2
	exit 1
fi

postgres_version=$("$pg_config_path" --version)
case "$postgres_version" in
	*" $package_pg_major".*)
		;;
	*)
		echo "this package requires PostgreSQL ${package_pg_major}; found: ${postgres_version}" >&2
		exit 1
		;;
esac

pkglibdir=$("$pg_config_path" --pkglibdir)
extension_dir=$("$pg_config_path" --sharedir)/extension
destdir=${DESTDIR:-}
library_source="$package_dir/lib/$library_name"

if [ ! -f "$library_source" ]; then
	echo "compiled library is missing: $library_source" >&2
	exit 1
fi

if [ ! -f "$extension_dir/vector.control" ]; then
	echo "pgvector is not installed for ${postgres_version}" >&2
	echo "install pgvector 0.8.x for the same PostgreSQL installation first" >&2
	exit 1
fi

library_target="${destdir}${pkglibdir}/$library_name"
control_target="${destdir}${extension_dir}/pgvector_hypo.control"
sql_target="${destdir}${extension_dir}/$sql_file"

install_package_files()
{
	install -d "$(dirname "$library_target")" "$(dirname "$control_target")"
	install -m 755 "$library_source" "$library_target"
	install -m 644 "$package_dir/share/pgvector_hypo.control" "$control_target"
	install -m 644 "$package_dir/share/$sql_file" "$sql_target"
}

if [ -n "$destdir" ] ||
	{ [ -w "$pkglibdir" ] && [ -w "$extension_dir" ]; }; then
	install_package_files
elif command -v sudo >/dev/null 2>&1; then
	sudo install -d "$(dirname "$library_target")" "$(dirname "$control_target")"
	sudo install -m 755 "$library_source" "$library_target"
	sudo install -m 644 \
		"$package_dir/share/pgvector_hypo.control" "$control_target"
	sudo install -m 644 "$package_dir/share/$sql_file" "$sql_target"
else
	echo "cannot write to PostgreSQL's installation directories and sudo is unavailable" >&2
	exit 1
fi

echo "Installed pgvector_hypo for ${postgres_version}."
echo "Next, run CREATE EXTENSION pgvector_hypo; in each database that needs it."
