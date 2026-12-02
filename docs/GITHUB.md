# GitHub publication

Create a **new private** repository, suggested name `ibm-mq-native-ha-ansible`. Do not modify an existing repository. GitHub CLI must be installed and authenticated interactively on a trusted connected workstation. No token in shell history or repo. Check license/redistribution and run independent secret scanner (e.g. approved Gitleaks) before publishing. Private is not a substitute for secret hygiene. The source-only RC can be published privately before clean-room testing, but not described as stable/certified. Do not upload proprietary packages or runtime material.

From a newly extracted project root (not the older controller workspace):

```bash
# Activate controller venv; do not place runtime inventory in repo.
bin/run validate inventories/example
python bin/scan-source.py
gh auth status
git init -b main
git add --all
git status --short
git diff --cached --stat
git diff --cached --check
# Review staged files locally and run approved independent secret scanner.
# Do not print or share any suspected secret.
git commit -m 'Integrate IBM MQ Native HA clean-install release candidate 2'
read -r -p 'New repository name [ibm-mq-native-ha-ansible]: ' REPO
REPO=${REPO:-ibm-mq-native-ha-ansible}
gh repo create "$REPO" --private --source=. --remote=origin --push
git remote -v
gh repo view --json nameWithOwner,visibility,url
```

If not logged in run `gh auth login` interactively first, with approved authentication flow; do not provide PAT to chat. If repository already exists, stop; choose new unique name, never force-push. Check GitHub Actions results; CI executes no target deployment. The GitHub workflow uses official action version tags; pin reviewed commit SHAs and lock transitive dependencies before stable release. Actual CI and remote repository creation were not executed here. After all runtime gates in VALIDATION pass, update status/version and tag stable `v1.0.0`; for current source-only version use `v1.0.0-rc.2` only if desired. Set protected main, required CI, review rules and secret scanning/push protection as supported by plan. Retain private visibility until separately approved.
