# Releasing

Two repositories, one history:

| Repository | Role |
| --- | --- |
| Working repo (private, in the organization) | All work: branches, pull requests, reviews, CI on self-hosted runners. Its `main` is the source of truth. |
| Release copy (the owner's account) | What readers see. It only ever receives fast-forwards of the working repo's `main`. Nobody commits to it directly. |

The same [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs in both. In the organization's working repo
every job runs on a self-hosted runner (labels `ci-linux`, `ci-windows`, `ci-macos`); anywhere else, including the
release copy, they run on GitHub-hosted `ubuntu-latest`, `windows-latest` and `macos-latest`. Python setup follows the
runner: `actions/setup-python` on GitHub's runners, `astral-sh/setup-uv` plus `uv python install` on self-hosted ones.
Pull requests from forks never run on the self-hosted runners.

## Publishing

Once per clone, name the release copy (keep the address out of the repo):

```sh
git remote add release https://github.com/<owner>/ops-pane-demo.git
```

Then, from an up-to-date clone of the working repo, on any OS:

```sh
git switch main
git pull --ff-only
python tools/publish_release.py            # dry run: checks everything, pushes nothing
python tools/publish_release.py --push     # push main to the release copy
```

To publish a tag as well, create it on `main` first: `git tag v0.1.0 main`, then
`python tools/publish_release.py --push --tag v0.1.0`.

The personal terms list comes from `$PRIVACY_TERMS_FILE` or `--terms`, and the owner's no-reply addresses from
`privacy-identities.txt` beside it (see the README's privacy section). Both stay outside the repository.

### What the script checks before anything is pushed

1. It fetches `origin/main`. The local `main` must equal it exactly, and the working tree must be clean.
2. The full-history privacy scan passes with the terms list (`tools/privacy_scan.py --history --require-terms`),
   so a missing list refuses too.
3. Every commit's author and committer email on `main` is the owner's no-reply address or `noreply@github.com`
   (GitHub's committer for merges made on github.com). `--allow-email` adds another (repeatable).
4. The release copy's `main`, if it exists, is an ancestor of the local `main`, so the push is a fast-forward. If
   the copy has diverged, the script stops and says so.
5. A tag passed with `--tag` must point at `main`.

It never force-pushes. Exit codes: `0` ok (pushed, up to date, or dry run), `1` refused or a git step failed (the
reason is printed), `2` usage error.

## After publishing

- Check that CI on the release copy's `main` is green on all jobs (macOS there runs on `macos-latest`).
- The owner reviews the README on the release copy. Changing its visibility is the owner's step.
