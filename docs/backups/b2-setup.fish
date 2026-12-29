#!/usr/bin/env fish
# Creates the six B2 buckets and their keys, and stores each key in OpenBao (one also in 1Password).
# The owner runs it, with his own OpenBao login. It prints no secret. Safe to run again: it skips what exists.

set -q BAO_ADDR; or set -gx BAO_ADDR https://bao.greyrock.io
bao token lookup >/dev/null; or begin
    echo "Log in to OpenBao first: bao login -no-print -method=oidc"
    exit 1
end

set -gx B2_ACCOUNT_INFO $XDG_RUNTIME_DIR/b2-setup.sqlite
function b2
    uvx --quiet b2 $argv
end
function finish --on-event fish_exit
    rm -f $B2_ACCOUNT_INFO
end

read -P 'B2 master keyID: ' -gx B2_APPLICATION_KEY_ID; or exit 1
read -s -P 'B2 master applicationKey: ' -gx B2_APPLICATION_KEY; or exit 1
b2 account authorize >/dev/null; or exit 1
set -e B2_APPLICATION_KEY_ID B2_APPLICATION_KEY

set -g endpoint (b2 account get | jq -r .s3endpoint)
set -g region (string match -rg '^https://s3\.([^.]+)\.backblazeb2\.com$' -- $endpoint); or begin
    echo "Unexpected S3 endpoint: $endpoint"
    exit 1
end
echo "Endpoint $endpoint"

set -g mirror '{"daysFromHidingToDeleting": 7, "daysFromUploadingToHiding": null, "fileNamePrefix": ""}'
set -g expire '{"daysFromHidingToDeleting": 1, "daysFromUploadingToHiding": 30, "fileNamePrefix": ""}'
set -g append listBuckets,listAllBucketNames,readBuckets,listFiles,readFiles,writeFiles

function setup -a bucket rule capabilities path used_by
    if bao kv metadata get kv/$path >/dev/null 2>&1
        echo "$bucket: kv/$path exists, skipped"
        return 0
    end
    if not b2 bucket get $bucket >/dev/null 2>&1
        b2 bucket create --lifecycle-rule $rule $bucket allPrivate >/dev/null; or return 1
    end
    set -l key (b2 key create --bucket $bucket $bucket $capabilities); or return 1
    set -l json (printf '%s\n' $key | jq -Rc --arg e $endpoint --arg r $region \
        'split(" ") | {access_key_id: .[0], secret_access_key: .[1], endpoint: $e, region: $r}'); or return 1
    if not printf '%s' $json | bao kv put kv/$path - >/dev/null
        echo "$bucket: storing the key failed; delete the key $bucket at Backblaze, then run this again"
        return 1
    end
    bao kv metadata put -custom-metadata="issuer=Backblaze, B2 application keys" -custom-metadata="name=$bucket" \
        -custom-metadata="used_by=$used_by" kv/$path >/dev/null; or return 1
    echo "$bucket: created, key in kv/$path"
end

setup home-ops-kopiur-backups $mirror $append,deleteFiles cluster/backblaze-b2-kopiur 'kopiur RepositoryReplication'; or exit 1
setup home-ops-cnpg-backups $mirror $append,deleteFiles cluster/backblaze-b2-cnpg offsite-sync; or exit 1
setup home-ops-nextcloud-backups $mirror $append,deleteFiles cluster/backblaze-b2-nextcloud offsite-sync; or exit 1
setup home-ops-technitium-backups $expire $append hosts/dns-01/backblaze-b2-technitium-backups 'dns-01: technitium-backup'; or exit 1
setup home-ops-openbao-backups $expire $append hosts/nas/backblaze-b2-openbao-backups 'nas: openbao-backup'; or exit 1
setup bonk-squad-fluxer $expire $append hosts/fluxer/backblaze-b2-backups 'fluxer: fluxer-backup-sweep'; or exit 1

# An OpenBao restore cannot read its key from OpenBao.
set -l title 'Backblaze - B2 - OpenBao Backups'
if op item get $title --vault OpenBao >/dev/null 2>&1
    echo "1Password: $title exists, skipped"
else
    bao kv get -format=json kv/hosts/nas/backblaze-b2-openbao-backups | jq --arg t $title \
        '{title: $t, category: "API_CREDENTIAL", fields: [.data.data | to_entries[] |
          {id: .key, label: .key, value: .value, type: (if .key == "secret_access_key" then "CONCEALED" else "STRING" end)}]}' |
        op item create --vault OpenBao - >/dev/null; or exit 1
    echo "1Password: created $title"
end
