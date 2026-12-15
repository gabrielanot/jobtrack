#!/bin/sh
# Prepares the folders JobTrack writes to, then runs the command (the server)
# as the unprivileged "jobtrack" user.
#
# docker-compose mounts ./data and ./uploads from the host. Their owner on the
# host is unknown in advance: Docker creates a missing folder as root, and
# versions of this image before the switch away from root wrote root-owned
# files into them. So the container starts as root, hands those folders to
# jobtrack, and only then gives up root for good.
set -e

APP_USER=jobtrack

# Default to /app/data/jobtrack.db if DATABASE_PATH is not set
DB_PATH=${DATABASE_PATH:-/app/data/jobtrack.db}
DB_DIR=$(dirname "$DB_PATH")
UPLOAD_PATH=${UPLOAD_DIR:-/app/uploads/resumes}

# Create the directories and the database file if they don't exist
mkdir -p "$DB_DIR" "$UPLOAD_PATH"
touch "$DB_PATH"

if [ "$(id -u)" = "0" ]; then
    # SQLite needs to write the database folder as well as the file (for its
    # journal), and settings.json is private to its owner. Only the folders
    # and what sits directly in them change owner, and only if needed: never
    # a whole tree, in case a path points somewhere unexpected.
    find "$DB_DIR" "$UPLOAD_PATH" -maxdepth 1 ! -user "$APP_USER" \
        -exec chown "$APP_USER:$APP_USER" {} +

    export HOME="/home/$APP_USER"
    # --init-groups drops root's supplementary groups; --no-new-privs stops
    # any later program from gaining privileges (setuid binaries).
    exec setpriv --reuid="$APP_USER" --regid="$APP_USER" --init-groups --no-new-privs -- "$@"
fi

# Started as another user already (docker run --user ...): nothing to drop.
exec "$@"
