#!/bin/sh
# Prepares the folders JobTrack writes to, then runs the command (the server)
# as an unprivileged user: "jobtrack" (uid/gid 10001), or the uid/gid given in
# PUID and PGID.
#
# docker-compose mounts ./data and ./uploads from the host. Their owner on the
# host is unknown in advance: Docker creates a missing folder as root, and
# versions of this image before the switch away from root wrote root-owned
# files into them. So the container starts as root, hands those folders to
# the app's user, and only then gives up root for good.
#
# PUID and PGID (both, or neither) make the app run as that uid/gid instead,
# usually the host user's own (`id -u`, `id -g`), so the files in a bind
# mount stay theirs. Root (0) is refused: the app never runs as root.
set -e

APP_USER=jobtrack
APP_ID=10001

fail() {
    echo "docker-entrypoint: $*" >&2
    exit 1
}

# A uid or gid: a whole number from 1 to 2147483647 (the range Docker
# accepts), without leading zeros.
check_id() {
    case $2 in
        0) fail "$1 must not be 0: the app never runs as root." ;;
        '' | *[!0-9]* | 0*) fail "$1 must be a whole number from 1 to 2147483647 (got '$2')." ;;
    esac
    if [ ${#2} -gt 10 ] || [ "$2" -gt 2147483647 ]; then
        fail "$1 must be a whole number from 1 to 2147483647 (got '$2')."
    fi
}

if [ -n "$PUID" ] || [ -n "$PGID" ]; then
    if [ -z "$PUID" ] || [ -z "$PGID" ]; then
        fail "set both PUID and PGID, or neither (got PUID='$PUID', PGID='$PGID')."
    fi
    check_id PUID "$PUID"
    check_id PGID "$PGID"
    RUN_UID=$PUID
    RUN_GID=$PGID
else
    RUN_UID=$APP_ID
    RUN_GID=$APP_ID
fi

# Default to /app/data/jobtrack.db if DATABASE_PATH is not set
DB_PATH=${DATABASE_PATH:-/app/data/jobtrack.db}
DB_DIR=$(dirname "$DB_PATH")
UPLOAD_PATH=${UPLOAD_DIR:-/app/uploads/resumes}

# Create the directories and the database file if they don't exist. A
# symlink left in place of the database (even a broken one) is not followed:
# this still runs as root, and the link may point anywhere.
mkdir -p "$DB_DIR" "$UPLOAD_PATH"
if [ ! -e "$DB_PATH" ] && [ ! -L "$DB_PATH" ]; then
    touch "$DB_PATH"
fi

if [ "$(id -u)" = "0" ]; then
    # SQLite needs to write the database folder as well as the file (for its
    # journal), and settings.json is private to its owner. Only the folders
    # and what sits directly in them change owner, and only if needed: never
    # a whole tree, in case a path points somewhere unexpected. Compared by
    # number, so data owned by 10001 is handed over when PUID/PGID change.
    #
    # Only folders and regular files: the previous user can leave symlinks
    # (and fifos, sockets, devices) here, and chown, run as root, would
    # otherwise follow a link and hand its target, anywhere in the
    # container, to the app's user. chown -h never follows one either.
    find "$DB_DIR" "$UPLOAD_PATH" -maxdepth 1 \( -type d -o -type f \) \
        \( ! -user "$RUN_UID" -o ! -group "$RUN_GID" \) \
        -exec chown -h "$RUN_UID:$RUN_GID" {} +

    # Started as root (the default), so root is dropped here, always with
    # --no-new-privs, which stops any later program from gaining privileges
    # (setuid binaries). Root's supplementary groups are dropped too:
    # --init-groups sets jobtrack's own, which needs its passwd entry; a
    # custom uid has none, so it gets no supplementary groups (--clear-groups).
    if [ -n "$PUID" ]; then
        # /home/jobtrack belongs to 10001; /tmp is writable by any uid.
        export HOME=/tmp
        exec setpriv --reuid="$RUN_UID" --regid="$RUN_GID" --clear-groups --no-new-privs -- "$@"
    fi
    export HOME="/home/$APP_USER"
    exec setpriv --reuid="$APP_USER" --regid="$APP_USER" --init-groups --no-new-privs -- "$@"
fi

# Started as another user already (docker run --user ...): nothing to drop,
# and --no-new-privs is not applied either (use docker run's own
# --security-opt no-new-privileges for that).
if [ -n "$PUID" ]; then
    echo "docker-entrypoint: not started as root, so PUID/PGID are ignored; running as uid $(id -u)." >&2
fi
exec "$@"
