# Local workspace

The current app checkout is the nested `local-app/` Git repository (remote
`k1kuma/raccoon-museum`). Run Git, tests and build commands from that directory.
The outer `fantasy-football-museum` checkout is a stale separate Git root with linked
worktrees; its untracked `local-app/` entry is not a pending app change.

Do not commit the nested repository as a submodule or delete either Git root.
If consolidating later, open the nested repository directly as the workspace; review
the old checkout's branches, worktrees, untracked files and remote history before
archiving it. Preserve any local credentials and ignored data securely.
