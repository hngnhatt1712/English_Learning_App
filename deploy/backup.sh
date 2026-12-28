#!/usr/bin/env bash
# Backs up the production database once and keeps the 7 newest backups.
#
# Installed as /usr/local/sbin/owla-backup, owned by root. After a change here, install it again:
#   sudo install -o root -g root -m 755 backup.sh /usr/local/sbin/owla-backup
#
# Every night:   owla-backup.timer
# By hand:       sudo systemctl start owla-backup.service   (or: sudo -u deploy owla-backup)
#
# Prints one line with the result. Exit code 1 means there is no new backup, or the disk is almost
# full. An old backup is deleted only after the new one has been read back completely.
set -euo pipefail
export PATH=/usr/local/bin:/usr/bin:/bin LC_ALL=C
umask 077

# Changed only for a rehearsal.
DIR=${OWLA_DIR:-/opt/owla}
PROJECT=${OWLA_PROJECT:-owla}
LOCK_WAIT=${OWLA_LOCK_WAIT:-1800}
DISK_LIMIT=${OWLA_DISK_LIMIT:-85}
readonly DIR PROJECT LOCK_WAIT DISK_LIMIT
readonly KEEP=7
# Not in backups/ itself: owla-deploy keeps only 5 files there.
readonly TARGET=$DIR/backups/nightly

fail() {
  echo "FAILED: $*" >&2
  exit 1
}

[[ -O $DIR ]] || fail "run this as the owner of the deploy directory (sudo -u deploy owla-backup)."
cd "$DIR"

# The same lock as owla-deploy, so a backup never runs in the middle of a migration.
exec 9> "$DIR/.deploy.lock"
flock --timeout "$LOCK_WAIT" 9 || fail "a deploy or another backup still holds the lock after $LOCK_WAIT seconds."

mkdir -p "$TARGET"
# Left behind when an earlier run was killed.
rm -f -- "${TARGET:?}"/*.partial
trap 'rm -f -- "${TARGET:?}"/*.partial' EXIT

# The database needs a moment when the timer catches up right after a reboot.
db=
for attempt in {1..24}; do
  db=$(docker ps --quiet --filter "label=com.docker.compose.project=$PROJECT" \
    --filter "label=com.docker.compose.service=db" --filter "label=com.docker.compose.oneoff=False" \
    --filter health=healthy)
  [[ -z $db && $attempt -lt 24 ]] || break
  sleep 5
done
[[ -n $db ]] || fail "the database container is not healthy."

started=$SECONDS
backup=$TARGET/$(date -u +%Y%m%dT%H%M%SZ).dump
# shellcheck disable=SC2016 # The variables belong to the container.
timeout --kill-after=30 600 docker exec "$db" sh -c 'exec pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' \
  > "$backup.partial" || fail "pg_dump did not finish."
# Reads every byte. "pg_restore --list" reads only the table of contents and accepts a truncated file.
timeout --kill-after=30 600 docker exec --interactive "$db" pg_restore -f /dev/null < "$backup.partial" \
  || fail "the new backup is not readable. The old ones are kept."
mv "$backup.partial" "$backup"

backups=("$TARGET"/*.dump)
while ((${#backups[@]} > KEEP)); do
  rm -f -- "${backups[0]}"
  backups=("${backups[@]:1}")
done

result="$(basename "$backup") $(stat --format %s "$backup") bytes $((SECONDS - started))s"
used=$(df --output=pcent "$DIR" | tail -n 1 | tr -dc 0-9)
if ((used > DISK_LIMIT)); then
  echo "$result, but the disk is $used% full"
  exit 1
fi
echo "$result"
