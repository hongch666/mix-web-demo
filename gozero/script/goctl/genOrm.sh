#!/bin/bash

execute=false
srcDir="gozero/script/sql"
outDir="./gozero/app/model"
pattern="*.sql"
template_home=""

while [[ $# -gt 0 ]]; do
	case $1 in
		-s) execute=true; shift ;;
		-srcDir) srcDir="$2"; shift 2 ;;
		-outDir) outDir="$2"; shift 2 ;;
		-pattern) pattern="$2"; shift 2 ;;
		--template) template_home="$2"; shift 2 ;;
		*) echo "Unknown option: $1"; exit 1 ;;
	esac
done

lower_camel() {
	local upper
	upper="$(awk -F'_' '{ for (i = 1; i <= NF; i++) printf "%s%s", toupper(substr($i, 1, 1)), substr($i, 2) }' <<<"$1")"
	printf "%s%s" "$(tr '[:upper:]' '[:lower:]' <<<"${upper:0:1}")" "${upper:1}"
}

extract_table_name() {
	sed -nE 's/^[[:space:]]*CREATE[[:space:]]+TABLE([[:space:]]+IF[[:space:]]+NOT[[:space:]]+EXISTS)?[[:space:]]+`?([A-Za-z0-9_]+)`?.*/\2/Ip' "$1" | head -n 1
}

# goctl 的 --ignore-columns 默认值（时间戳列）：命令行显式传参会整体覆盖默认值，所以必须一并带上
default_ignore_columns="create_at,created_at,create_time,update_at,updated_at,update_time"

# 从 DDL 的 "-- goctl:ignore-columns a,b" 标注里取本表额外忽略的列，取不到时输出空串
extract_ignore_columns() {
	sed -nE 's/^[[:space:]]*--[[:space:]]*goctl:ignore-columns[[:space:]]+([^[:space:]]+).*/\1/p' "$1" | head -n 1
}

script_dir=$(dirname "$(readlink -f "$0")")
repo_root=$(cd "$script_dir/../../.." && pwd)
cd "$repo_root" || exit 1
if [ -z "$template_home" ]; then template_home="$repo_root/gozero/template"; fi
template_home="$(cd "$template_home" && pwd)"

while IFS= read -r -d '' file; do
	table="$(extract_table_name "$file")"
	if [ -n "$table" ]; then target_dir="$outDir/$(lower_camel "$table")"; else target_dir="$outDir"; fi
	ignore_columns="$default_ignore_columns"
	extra_ignore_columns="$(extract_ignore_columns "$file")"
	if [ -n "$extra_ignore_columns" ]; then ignore_columns="$ignore_columns,$extra_ignore_columns"; fi
	args=("model" "mysql" "ddl" "--style" "goZero" "--home" "$template_home" "--src" "$file" "--dir" "$target_dir" "--ignore-columns" "$ignore_columns")
	if [ "$execute" = true ]; then goctl "${args[@]}"; else echo "Dry-run (pass -s to execute): goctl ${args[*]}"; fi
done < <(find "$srcDir" -maxdepth 1 -name "$pattern" -type f -print0)

# 实际执行生成后才格式化，dry-run 模式下没有文件变更无需格式化
if [ "$execute" = true ]; then
	format_script="$repo_root/scripts/quality/format.sh"
	if [ -f "$format_script" ]; then
		echo "Formatting generated code..."
		if ! bash "$format_script" gozero; then
			echo "Formatting failed, please run ./mix format gozero manually" >&2
			exit 1
		fi
	else
		echo "scripts/quality/format.sh not found, skip formatting, please run ./mix format gozero manually" >&2
	fi
fi
