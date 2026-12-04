# Hosted COSTRA on Render

COSTRA runs as a single Docker web service with a persistent disk. This profile keeps SQLite, uploads, backups and the server-generated Django signing key on the disk at `/var/data/costra`. The local Windows launchers use the existing `.local` path.

1. Push this version of the repository to GitHub.
2. In Render choose **New → Blueprint**, connect the repository, and review the proposed service and persistent disk. The Blueprint provisions a paid service. Review the cost before applying it.
3. When the deployment is live, open the service URL. In the Render service's **Environment** section, reveal `COSTRA_ADMIN_PASSWORD`. Sign in as `admin` with that generated password. Change it in COSTRA Settings after signing in. Future boots preserve the existing account and password.

The first runtime boot migrates SQLite, creates the administrator and populates the sample catalog and transactions. For a new workspace without sample data, set `COSTRA_DEMO` to `0` before the first deployment. Restarts preserve a populated database. The Render hostname is detected automatically. For a custom hostname, set `COSTRA_PUBLIC_HOST` to the hostname and configure its TLS termination at the hosting provider.

SQLite uses one web service instance and one Gunicorn worker. COSTRA refuses to start the container without the persistent mount. Backups can be created and downloaded through Settings. The offline restore command requires maintenance access to that volume while the web process is stopped. An existing Windows database is separate from the hosted demo and is never copied by a Git push.

Use the Render Blueprint for this hosting profile. Vercel Functions provide temporary writable storage and do not meet this profile's persistent-volume requirement.
