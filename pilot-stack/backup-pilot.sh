#!/usr/bin/env bash
# Back up the pilot's data before a change of its data or schema:
#
#   backup-pilot.sh <label>
#
# 1. checks the disk where the backup is written (/System/Volumes/Data: at least 10 GB free) and the disk inside the
#    Weaviate container (below 85 % used: Weaviate turns read-only at 90 %);
# 2. dumps the databases hcc_pilot and dify_plugin_pilot (pg_dump -Fc) into HCC/backups/hcc-pilot-before-<label>-<stamp>/;
# 3. writes a Weaviate backup pilot-before-<label>-<stamp> (manage.py weaviate_backup create, the pilot's environment)
#    and a README.txt naming both.
#
# Exits non-zero when a step fails; the change it guards must not go on then. Old backups are never deleted here.
set -euo pipefail

label=${1:-}
[[ $label =~ ^[a-z0-9][a-z0-9-]*$ ]] || { echo "usage: backup-pilot.sh <label> (lowercase letters, digits, dashes)"; exit 2; }

HERE=$(cd "$(dirname "$0")" && pwd)
HCC=$(cd "$HERE/../.." && pwd)
PG=hcc-dev-postgres-1
WEAVIATE=hcc-dev-weaviate-1
stamp=$(date +%y%m%d-%H%M)
name=pilot-before-$label-$stamp
dir=$HCC/backups/hcc-$name

free_gb=$(df -g /System/Volumes/Data | awk 'NR == 2 {print $4}')
if ((free_gb < 10)); then echo "only $free_gb GB free on /System/Volumes/Data (at least 10 needed)"; exit 1; fi
used=$(docker exec "$WEAVIATE" df /var/lib/weaviate | awk 'NR == 2 {gsub("%", "", $5); print $5}')
if [[ -z $used ]] || ((used >= 85)); then echo "Weaviate's disk is ${used:-?} % used (below 85 needed)"; exit 1; fi
volume=$(docker inspect "$WEAVIATE" --format '{{range .Mounts}}{{.Name}} {{end}}')
[[ " $volume" == *" hcc-pilot-weaviate "* ]] || { echo "Weaviate does not run on the pilot's volume"; exit 1; }

mkdir -p "$dir"
for db in hcc_pilot dify_plugin_pilot; do
  docker exec "$PG" pg_dump -U postgres -Fc "$db" >"$dir/$db.dump"
  docker exec -i "$PG" pg_restore -l <"$dir/$db.dump" >/dev/null || { echo "the dump of $db does not read back"; exit 1; }
done
"$HERE/pilot-stack.sh" manage weaviate_backup create "$name"

cat >"$dir/README.txt" <<EOF
pilot state before: $label
database dumps here (pg_dump -Fc): hcc_pilot.dump, dify_plugin_pilot.dump
Weaviate backup id: $name (HCC-BE/docker/weaviate-backups/$name)
free on /System/Volumes/Data before: $free_gb GB; Weaviate disk used before: $used %
restore (asks the user first: it takes the real knowledge base, apps and conversations back to this moment):
  pg_restore --clean into both databases, then pilot-stack.sh manage weaviate_backup restore $name
EOF
echo "backup: $dir ($(du -sh "$dir" | cut -f1)), Weaviate $name"
