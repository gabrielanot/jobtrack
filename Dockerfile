# Use an official Python runtime as a parent image
FROM python:3.11-slim

# The app runs as this unprivileged user, never as root; see docker-entrypoint.sh.
RUN groupadd --system --gid 10001 jobtrack \
    && useradd --system --uid 10001 --gid jobtrack --create-home --shell /usr/sbin/nologin jobtrack

# Set the working directory in the container
WORKDIR /app

# Copy the requirements file and install the runtime dependencies only (no test
# or lint tools; those are in requirements-dev.txt)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the backend and frontend directories. They stay owned by root, so the
# app can read its code but not change it.
COPY ./backend /app/backend
COPY ./frontend /app/frontend
# Copy the entrypoint script
COPY docker-entrypoint.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

# Where the app keeps its data. Set here, not only in docker-compose.yml, so that
# the entrypoint and the app agree on it; otherwise the app falls back to
# /app/jobtrack.db, which is inside the image and not writable by jobtrack.
ENV DATABASE_PATH=/app/data/jobtrack.db

# Expose the port the app runs on
EXPOSE 8000

# The entrypoint starts as root only to prepare the data folders, which
# docker-compose mounts from the host, then runs the command as jobtrack.
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
