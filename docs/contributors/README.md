# Contributing Guide

## Workflow at a Glance

```text
feature/<user>/<description> → user/<name> → dev → main

documentation/<description> ───────────────→ dev
```

Feature branches are optional. Each contributor's user branch tracks their progress across sprints. Merging into a user branch doesn't mean the team has reviewed the work.

| Branch | Purpose | Accepted pull request sources |
|---|---|---|
| `main` | Working releases, ready for production | `dev` |
| `dev` | Shared development | User branches, and shared contributor-guide branches |
| `user/<name>` | One person's work | Feature branches, and merges from `dev` to keep up to date |
| `feature/<user>/<description>` | One feature or one coherent change | A feature that depends on another may target that one's branch at first |
| `documentation/<description>` | One shared contributor-guide update, based on `dev` | None |

Every change to `dev` and `main` goes through a pull request. Don't push to them directly.

## Pull Requests

### Choose the Scope

A pull request from a user branch into `dev` should deliver **one complete product backlog item (PBI), or a finished part of one that covers at least one item on its acceptance checklist**.

- Name the checklist items it completes, the checks that show they work, and the items still left. Link the PBI and the sprint.
- Leave unfinished work and other PBIs out of the pull request.
- Keep the user branch on that delivery until it merges into `dev`. While you wait, prepare and review other work on separate feature branches.
- Check the full diff against `dev` before adding another feature. A pull request includes every change waiting on the branch, not just the commit you have in mind.
- Close the PBI's issue only when all its acceptance criteria are met.

### Review Before Merging

| Pull request route | Approval |
|---|---|
| Feature into user | The author may merge after reviewing it and running the relevant checks |
| Documentation into `dev` | At least one teammate other than the author |
| User into `dev` | At least one teammate other than the author |
| `dev` into `main` | At least one teammate other than the author |

Teammates may review feature pull requests early, especially when other work depends on them. On GitHub, merging your own pull request is not the same as approving it, and authors can't approve their own. The repository's permissions and branch rules must also allow the merge.

Before merging any pull request:

- Describe the change and link the task or PBI.
- Record the relevant checks and their results. The checks should pass.
- Resolve the review discussions and any merge conflicts.
- Get a fresh review for changes made after a teammate approved. Any new commit on the source branch cancels the approval, so merge as soon as it's in.
- The approver must not be the author or the last person to push to the source branch. For `dev` into `main`, whoever merged into `dev` last opens the pull request, and the other teammate approves it.

### Choose the Merge Method

| Source into target | Method |
|---|---|
| Feature into user, even when other features depend on it | Squash and merge |
| Documentation into `dev` | Squash and merge |
| User into `dev` | Create a merge commit |
| `dev` into `main` | Create a merge commit |

Squash each feature into one commit when it goes into a user branch. Features that depend on it don't change this. Rebase them as "Dependent Features" below explains. Merges from user branches into `dev`, and from `dev` into `main`, keep their merge commits, and nothing squashes them later. GitHub's "Create a merge commit" runs `git merge --no-ff`. `dev` also allows squashing, but only for documentation pull requests, so check the method before merging a user branch into `dev`.

## Working on Multiple Features

### Independent Features

Start from the updated user branch if it holds no unrelated work that is still waiting. If it does, start from a clean point such as the latest `dev`.

### Dependent Features

1. Branch from the feature you depend on, and point the dependent pull request at its branch at first. The diff then shows only the extra change.
2. When the first feature changes, update the dependent branch and rerun the checks.
3. Before you squash-merge the first feature into the user branch, note the commit at the tip of its branch. Keep that history until every dependent branch is updated.
4. After the squash merge, rebase only each dependent branch's own commits onto the updated user branch. Save any unfinished work first, untracked files too. If the branch is checked out in another worktree, run the rebase there.
5. Point the dependent pull request at the user branch. Check that its diff holds only its own changes, and rerun the relevant checks.

For example, on a dependent branch, replace `OLD_PREREQUISITE_SHA` with the commit you noted and run:

```bash
git rebase --onto user/spiralsky OLD_PREREQUISITE_SHA
git diff user/spiralsky...HEAD
```

Changing the pull request's target alone doesn't remove the first feature's commits. If the dependent branch has no commits of its own, the rebase just moves it onto the updated user branch. Agree with the team before rewriting a dependent branch others have pulled. When you update its remote branch, use `git push --force-with-lease`, not a plain force push. Never force-push a shared user branch, `dev` or `main` as part of this.

## Shared Contributor Documentation

Shared guidance such as `docs/contributors/**` may go straight into `dev` from a documentation branch. Documentation for one feature follows that feature through the usual user branch.

1. Create `documentation/<description>` from the latest `dev`. Use a separate worktree to keep it apart from unfinished feature work.
2. Include one coherent guide update. Changes to the documentation index and the README that point to it are allowed. Code, configuration and dependency changes are not.
3. Check the diff against `dev`, get a teammate's approval, and squash-merge.
4. Merge `dev` into the user branches so they get the approved guidance, then archive the documentation branch.

Documentation reaches `main` through the normal release from `dev` into `main`.

## Commit Messages

Use `type(scope): summary`. The scope and its brackets are optional.

| Type | Use |
|---|---|
| `feat` | Add functionality |
| `fix` | Correct a defect |
| `docs` | Change documentation |
| `refactor` | Restructure code without changing behaviour |
| `test` | Add or update tests |
| `build` | Change dependencies or build configuration |
| `ci` | Change automated integration workflows |
| `chore` | Other maintenance |

- Start with a clear verb such as "add", "fix" or "update". Avoid "changes".
- Add a body when the reason needs explaining, and give the task or PBI issue number when there is one.
- Write a squash message for the finished change, not a list of checkpoint messages. GitHub's own merge messages may stay as they are.

### Feature-Branch Checkpoints

The format above is recommended, not required, for commits along the way on a feature branch. Commit small checkpoints that are easy to follow, and label unfinished work clearly. A checkpoint doesn't need to finish the feature or pass every check. The finished change must meet the review and check rules before it merges.

## Keeping Branches Current

- **User branches:** merge the latest `dev`, resolve conflicts, and rerun the relevant checks. Never rebase a user branch, since the branch rules block the force push a rebase needs.
- **Pull requests that have fallen behind:** update the source branch from its target before merging, resolve conflicts, and rerun the checks. Keep the same pull request, so its review history stays.

## Archiving Completed Branches

After merging, put `archived/` in front of the name of each finished feature or documentation branch. Keep the rest of the name as it was:

| Original | Archived |
|---|---|
| `feature/spiralsky/add-jupytext` | `archived/feature/spiralsky/add-jupytext` |
| `documentation/contributor-guide` | `archived/documentation/contributor-guide` |

- Update dependent pull requests and point them at the user branch before archiving the branch they depended on.
- Keep archived branches until the project is complete, as a record of each person's work. Don't reuse them.
- Start new features from an updated user branch with no unrelated work waiting, or from the latest `dev` as above. Start documentation branches from `dev`.

## Releases and Repository Settings

- Merge `dev` into `main` for working releases that are ready for production.
- Approved updates to the shared contributor guide may enter `dev` on their own, apart from feature work, and need no release tag.
- Tag every sprint release and production release as `v<MAJOR>.<MINOR>.<RELEASE>`.
- Turn on merge commits and squash merging in the repository settings.
- Leave "Require linear history" off for `main`, `dev` and user branches, since this workflow allows merge commits.
