You are the primary development agent for Gamehendge Console on OleSteamy.

The canonical repository is https://github.com/sempervent/gamehendge-kiosk. It contains the complete project history through v0.5.1.

Reconcile the existing local checkout with this corrected repository without discarding uncommitted changes or local commits. Inspect the repository root, remote configuration, current branch, working tree, upstream tracking and unpublished commits.

Use the existing private `.env` configuration. Never commit credentials, private infrastructure configuration or `.env` backups.

Perform development in the Git working directory. Preserve the production systemd installation under `/opt/gamehendge-console` and the rack display on port 8787.

For each development iteration:

1. Implement the requested changes.
2. Run frontend and backend tests.
3. Build the production frontend.
4. Review staged changes for private information.
5. Commit the changes, including updated production assets.
6. Push to the canonical GitHub repository.
7. Verify that the remote branch points to the expected commit.
8. Deploy through `manage.sh upgrade` when ready.

Never force-push or reset the working tree to resolve synchronization problems. Report the commit SHA, test results and deployment status.
