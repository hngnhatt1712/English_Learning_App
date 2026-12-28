#!/usr/bin/env bash
# Deploys one commit of develop on the production server. Rolls back by itself when the new version fails.
#
# Installed as /usr/local/sbin/owla-deploy, owned by root. After a change here, install it again:
#   sudo install -o root -g root -m 755 deploy.sh /usr/local/sbin/owla-deploy
#
# GitHub Actions: the key in ~deploy/.ssh/authorized_keys can only run this script (command="..."),
#   and the text sent over SSH must be the full commit hash.
# By hand on the server:  sudo -u deploy owla-deploy <commit>
# To go back to an older version, deploy its commit. This works only while both versions have the
# same database schema, because the database is never downgraded.
#
# GitHub shows the output of this script to everyone. Print only fixed messages with say();
# the output of every command goes to a file in $DIR/logs.
set -euo pipefail
export PATH=/usr/local/bin:/usr/bin:/bin LC_ALL=C
# Compose prefers variables of the shell over the .env file.
unset BACKEND_IMAGE
umask 077

# Changed only for a rehearsal. An SSH client cannot set them: sshd ignores unknown variables.
DIR=${OWLA_DIR:-/opt/owla}
IMAGE=${OWLA_IMAGE:-ghcr.io/hngnhatt1712/owla-backend}
PROJECT=${OWLA_PROJECT:-owla}
FILES_URL=${OWLA_FILES_URL:-https://raw.githubusercontent.com/hngnhatt1712/English_Learning_App}

COMMIT=${SSH_ORIGINAL_COMMAND-${1-}}
if [[ ! $COMMIT =~ ^[0-9a-f]{40}$ ]]; then
  echo "Refused: send exactly one full commit hash (40 characters, 0-9 and a-f)." >&2
  exit 2
fi
if [[ ! -O $DIR ]]; then
  echo "Refused: run this as the owner of the deploy directory (sudo -u deploy owla-deploy <commit>)." >&2
  exit 2
fi

# Compose needs a readable current directory, and the home of the caller may not be.
cd "$DIR"
readonly DIR IMAGE PROJECT FILES_URL COMMIT
readonly NEW_IMAGE=$IMAGE:$COMMIT
readonly COMPOSE_FILE_NAME=docker-compose.prod.yml

# A lost connection must not stop a deploy halfway: go on without the client.
trap '' HUP PIPE

exec 9> "$DIR/.deploy.lock"
if ! flock --nonblock 9; then
  echo "Refused: another deploy is running." >&2
  exit 3
fi

mkdir -p "$DIR/logs" "$DIR/backups"
LOG=$DIR/logs/$(date -u +%Y%m%dT%H%M%SZ)-${COMMIT:0:12}.log
WORK=$(mktemp -d)
RESULT=failed
readonly LOG WORK

finish() {
  rm -rf "$WORK"
  rm -f "$DIR/.env.new" "$DIR/$COMPOSE_FILE_NAME.new" "$DIR"/backups/*.partial
  echo "$(date +%Y-%m-%dT%H:%M:%S%z) commit=$COMMIT result=$RESULT duration=${SECONDS}s" >> "$DIR/deploy.log"
}
trap finish EXIT

say() {
  echo "$*" >> "$LOG"
  # The client may be gone.
  echo "$*" 2> /dev/null || true
}

fail() {
  say "FAILED: $*"
  say "Details are on the server, in $LOG"
  exit 1
}

# compose <file> <arguments>: relative paths and .env always belong to $DIR.
compose() {
  local file=$1
  shift
  timeout --kill-after=30 900 docker compose --progress plain --project-name "$PROJECT" --project-directory "$DIR" \
    --env-file "$DIR/.env" --file "$file" "$@" < /dev/null >> "$LOG" 2>&1
}

# container <service> [docker ps options]: ID of the running container, or nothing.
container() {
  local service=$1
  shift
  docker ps --quiet --filter "label=com.docker.compose.project=$PROJECT" \
    --filter "label=com.docker.compose.service=$service" --filter "label=com.docker.compose.oneoff=False" "$@"
}

setting() {
  sed -n "s/^$1=//p" "$DIR/.env"
}

# keep_newest <count> <files, oldest first>
keep_newest() {
  local count=$1
  shift
  while (($# > count)); do
    rm -f -- "$1"
    shift
  done
}

check_health() {
  local image=$1 domain port backend patience=30 tls=()
  domain=$(setting DOMAIN)
  port=$(setting HTTPS_PORT)
  # The value may also hold an address, as in 127.0.0.1:18443.
  port=${port##*:}
  port=${port:-443}
  # Caddy signs the certificate for "localhost" itself.
  [[ $domain != localhost ]] || tls=(--insecure)
  # The first certificate takes a while. Later, a long wait only delays the rollback.
  [[ -n $previous_image ]] || patience=120
  curl --silent --show-error --fail "${tls[@]}" --resolve "$domain:$port:127.0.0.1" --max-time 15 \
    --retry 24 --retry-delay 5 --retry-max-time "$patience" --retry-all-errors \
    "https://$domain:$port/health" >> "$LOG" 2>&1 || return 1
  backend=$(container backend --filter health=healthy)
  [[ -n $backend && $(docker inspect --format '{{.Config.Image}}' "$backend") == "$image" ]]
}

# Caddyfile is mounted as a single file, so a container can still hold a replaced one.
refresh_caddy() {
  local caddy
  caddy=$(container caddy)
  [[ -n $caddy ]] || return 1
  if docker exec "$caddy" cat /etc/caddy/Caddyfile 2>> "$LOG" | cmp --silent - "$DIR/Caddyfile"; then
    for _ in {1..5}; do
      # Fails for a moment after Caddy starts. Does nothing when the configuration is the same.
      ! docker exec "$caddy" caddy reload --config /etc/caddy/Caddyfile >> "$LOG" 2>&1 || return 0
      sleep 1
    done
    return 1
  fi
  compose "$DIR/$COMPOSE_FILE_NAME" up --detach --wait --wait-timeout 60 --no-deps --force-recreate caddy
}

# activate <directory with the three files> <backend image>
# Callers use "if" or "||", which turns "set -e" off in here: keep every step in the && chain.
activate() {
  local source=$1 image=$2
  # .env and the Compose file are replaced in one step, so they are never half written.
  # Caddyfile is overwritten in place, because the running container is tied to this very file.
  install -m 600 "$source/.env" "$DIR/.env.new" \
    && install -m 644 "$source/$COMPOSE_FILE_NAME" "$DIR/$COMPOSE_FILE_NAME.new" \
    && cat "$source/Caddyfile" > "$DIR/Caddyfile" \
    && chmod 644 "$DIR/Caddyfile" \
    && mv -f "$DIR/$COMPOSE_FILE_NAME.new" "$DIR/$COMPOSE_FILE_NAME" \
    && mv -f "$DIR/.env.new" "$DIR/.env" \
    && compose "$DIR/$COMPOSE_FILE_NAME" up --detach --wait --wait-timeout 180 --no-deps db backend caddy \
    && refresh_caddy \
    && check_health "$image"
}

say "Deploying $COMMIT"

# --- 1. Image. Only develop can publish one, so an unknown commit stops here. ---
say "Pulling the image"
timeout 600 docker pull --quiet "$NEW_IMAGE" >> "$LOG" 2>&1 \
  || fail "no image for this commit. Is it on develop, and has the publish job finished?"
revision=$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$NEW_IMAGE")
[[ $revision == "$COMMIT" ]] || fail "the image was built from a different commit."

# --- 2. Configuration of the same commit, checked before anything changes. ---
say "Checking the configuration files"
staged=$WORK/new
mkdir "$staged"
for name in "$COMPOSE_FILE_NAME" Caddyfile; do
  curl --silent --show-error --fail --max-time 30 --retry 3 --output "$staged/$name" \
    "$FILES_URL/$COMMIT/deploy/$name" 2>> "$LOG" || fail "could not download $name."
done
[[ $(grep -c '^BACKEND_IMAGE=' "$DIR/.env") == 1 ]] || fail ".env must have exactly one BACKEND_IMAGE line."
sed "s|^BACKEND_IMAGE=.*|BACKEND_IMAGE=$NEW_IMAGE|" "$DIR/.env" > "$staged/.env"

# Everything before the switch uses the new image without touching .env.
staged_compose() {
  BACKEND_IMAGE=$NEW_IMAGE compose "$staged/$COMPOSE_FILE_NAME" "$@"
}
# run_task <service>: runs a one-shot service and removes its container.
run_task() {
  if staged_compose run --rm --no-deps -T "$1"; then
    return 0
  fi
  # A timeout stops only the client, so a hanging container is still there.
  docker ps --all --quiet --filter "label=com.docker.compose.project=$PROJECT" \
    --filter "label=com.docker.compose.service=$1" --filter "label=com.docker.compose.oneoff=True" \
    | xargs --no-run-if-empty docker rm --force >> "$LOG" 2>&1 || true
  return 1
}
staged_compose config --quiet || fail "$COMPOSE_FILE_NAME is not valid with this .env."
caddy_image=$(docker compose --project-name "$PROJECT" --env-file "$staged/.env" \
  --file "$staged/$COMPOSE_FILE_NAME" config --images 2>> "$LOG" | grep -E '(^|/)caddy[:@]' | sort -u) \
  || fail "the Caddy image is not defined."
docker run --rm --network none --env "DOMAIN=$(setting DOMAIN)" \
  --volume "$staged/Caddyfile:/etc/caddy/Caddyfile:ro" "$caddy_image" \
  caddy validate --config /etc/caddy/Caddyfile >> "$LOG" 2>&1 || fail "Caddyfile is not valid."

# --- 3. Backup ---
db=$(container db)
if [[ -n $db ]]; then
  say "Backing up the database"
  backup=$DIR/backups/$(date -u +%Y%m%dT%H%M%SZ)-before-${COMMIT:0:12}.dump
  # shellcheck disable=SC2016 # The variables belong to the container.
  docker exec "$db" sh -c 'exec pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > "$backup.partial" 2>> "$LOG" \
    || fail "the database backup failed. Nothing was changed."
  # Reads every byte. "--list" reads only the table of contents and accepts a truncated file.
  docker exec --interactive "$db" pg_restore -f /dev/null < "$backup.partial" 2>> "$LOG" \
    || fail "the database backup is not readable. Nothing was changed."
  mv "$backup.partial" "$backup"
  keep_newest 5 "$DIR"/backups/*.dump
fi

# --- 4. Database, while the old backend keeps serving. A version that is not healthy is no way back. ---
previous_image=
backend=$(container backend --filter health=healthy)
[[ -z $backend ]] || previous_image=$(docker inspect --format '{{.Config.Image}}' "$backend")

say "Updating the database"
staged_compose up --detach --wait --wait-timeout 120 --no-recreate db || fail "the database did not start."
run_task migrate || fail "the migration failed. The old version keeps running."
run_task content || fail "loading the content failed. The old version keeps running."

# --- 5. Switch. From here on, finish or roll back, whatever happens to the caller. ---
trap '' INT TERM
old=$WORK/old
mkdir "$old"
for name in .env "$COMPOSE_FILE_NAME" Caddyfile; do
  [[ ! -e $DIR/$name ]] || cp "$DIR/$name" "$old/$name"
done

say "Starting the new version"
if ! activate "$staged" "$NEW_IMAGE"; then
  say "The new version is not healthy"
  compose "$DIR/$COMPOSE_FILE_NAME" ps --all || true
  compose "$DIR/$COMPOSE_FILE_NAME" logs --no-color --tail 200 || true
  [[ -n $previous_image ]] || fail "there is no healthy version to go back to. Everything is left as it is."
  say "Rolling back"
  if activate "$old" "$previous_image"; then
    RESULT=rolled-back
    fail "rolled back. The previous version is serving again."
  fi
  RESULT=rollback-failed
  fail "THE ROLLBACK FAILED TOO. The API may be down."
fi
RESULT=success

# --- 6. Clean up: keep this image and the previous one. ---
if [[ -n $previous_image && $previous_image != "$NEW_IMAGE" ]]; then
  docker image ls --format '{{.Repository}}:{{.Tag}}' "$IMAGE" | while read -r image; do
    [[ $image == "$NEW_IMAGE" || $image == "$previous_image" ]] || docker image rm "$image" >> "$LOG" 2>&1 || true
  done
fi
keep_newest 20 "$DIR"/logs/*.log
say "Done: $COMMIT is live"
