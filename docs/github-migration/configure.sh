#!/usr/bin/env bash
# Owner's settings for a repository moved to GitHub (docs/github-migration/plan.md, M5 and M8).
# Runs as the owner's own gh login; agents have no admin access.
#   configure.sh settings <repo>
#   configure.sh ruleset <repo> <approvals> [required check...]
set -euo pipefail

org=greyrock-labs
action=${1:?settings or ruleset}
repo=$org/${2:?repository name}

case "$action" in
settings)
  gh api --silent -X PATCH "repos/$repo" \
    -F allow_squash_merge=true -F allow_merge_commit=false -F allow_rebase_merge=false \
    -F allow_auto_merge=true -F delete_branch_on_merge=true
  gh api --silent -X PUT "repos/$repo/actions/permissions/workflow" \
    -f default_workflow_permissions=read -F can_approve_pull_request_reviews=false
  gh api --silent -X PUT "repos/$repo/actions/permissions/fork-pr-contributor-approval" \
    -f approval_policy=all_external_contributors
  gh api --silent -X PUT "orgs/$org/teams/agents/repos/$repo" -f permission=push
  gh api "repos/$repo" \
    --jq '{allow_squash_merge,allow_merge_commit,allow_rebase_merge,allow_auto_merge,delete_branch_on_merge}'
  gh api "repos/$repo/actions/permissions/workflow"
  gh api "repos/$repo/actions/permissions/fork-pr-contributor-approval"
  ;;
ruleset)
  approvals=${3:?number of approvals}
  # A check only counts when the expected App reports it: greyrock-kritika or GitHub Actions.
  kritika=6435344
  actions=15368
  jq -n --argjson approvals "$approvals" --argjson kritika "$kritika" --argjson actions "$actions" \
    '{
      name: "Main", target: "branch", enforcement: "active",
      conditions: {ref_name: {include: ["~DEFAULT_BRANCH"], exclude: []}},
      # Role 5 is the repository admin.
      bypass_actors: [{actor_id: 5, actor_type: "RepositoryRole", bypass_mode: "pull_request"}],
      rules: ([
        {type: "deletion"},
        {type: "non_fast_forward"},
        {type: "pull_request", parameters: {
          required_approving_review_count: $approvals, allowed_merge_methods: ["squash"],
          dismiss_stale_reviews_on_push: false, require_code_owner_review: false,
          require_last_push_approval: false, required_review_thread_resolution: false}}
      ] + (if ($ARGS.positional | length) > 0 then [
        {type: "required_status_checks", parameters: {
          strict_required_status_checks_policy: false,
          required_status_checks: [$ARGS.positional[] | {
            context: ., integration_id: (if startswith("Kritika") then $kritika else $actions end)}]}}
      ] else [] end))
    }' --args "${@:4}" |
    gh api -X POST "repos/$repo/rulesets" --input - \
      --jq '{name, enforcement, bypass_actors, rules: [.rules[].type],
        checks: [.rules[] | select(.type == "required_status_checks") | .parameters.required_status_checks[].context]}'
  ;;
*)
  echo "unknown action: $action" >&2
  exit 1
  ;;
esac
