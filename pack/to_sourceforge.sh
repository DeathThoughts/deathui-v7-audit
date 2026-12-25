#!/bin/bash
# Puts files into the download area of a SourceForge project, with rsync over SSH as SourceForge's help describes it:
#   SOURCEFORGE_KEY=<private key> pack/to_sourceforge.sh USER PROJECT FOLDER FILE...
# A file gets its name there only when it is complete, because the mirrors copy whatever they see. At the end SourceForge
# reads every file again and compares it with ours.
set -euo pipefail

fail() { echo "to_sourceforge: $*" >&2; exit 1; }

[[ $# -ge 4 ]] || fail 'usage: to_sourceforge.sh USER PROJECT FOLDER FILE...'
user=${1,,} project=${2,,} folder=$3
shift 3
# These three end up in a path on the server.
[[ $user =~ ^[a-z0-9][a-z0-9_-]+$ ]] || fail "this is not a SourceForge user name: $user"
[[ $project =~ ^[a-z0-9][a-z0-9-]{2,29}$ ]] || fail "this is not the name in a SourceForge project's address: $project"
[[ $folder =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || fail "this is not a folder name: $folder"

# The tests set these four to a server of their own.
host=${SF_HOST:-frs.sourceforge.net} port=${SF_PORT:-22} root=${SF_ROOT:-/home/frs/project} pause=${SF_PAUSE:-60}
# The ED25519 key of frs.sourceforge.net on SourceForge's help page "SSH Key Fingerprints", read on 25 December 2026.
pin=${SF_PIN:-SHA256:209BDmH3jsRyO9UeGPPgLWPSegKmYCBIya0nR/AWWCY}

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# A key that was copied out of a Windows editor has CRLF line ends, and ssh refuses it with a message that helps nobody.
(umask 077 && tr -d '\r' <<< "${SOURCEFORGE_KEY:?is empty. It holds the private key.}" > "$work/key")
unset SOURCEFORGE_KEY
ssh-keygen -y -P '' -f "$work/key" > "$work/key.pub" 2> /dev/null ||
    fail 'SOURCEFORGE_KEY is not a private key without a passphrase. Is it the file without .pub, from its first line to its last?'
echo "Our key: $(ssh-keygen -lf "$work/key.pub" | cut -d' ' -f2)"

ssh-keyscan -T 30 -t ed25519 -p "$port" "$host" > "$work/hosts" 2> /dev/null || true
seen=$(ssh-keygen -lf "$work/hosts" 2> /dev/null | cut -d' ' -f2 | sort -u) || true
[[ $seen == "$pin" ]] || fail "$host shows the host key ${seen:-(none)} instead of $pin"

options="-i $work/key -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$work/hosts"
options+=" -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=30 -o ServerAliveInterval=30 -o ServerAliveCountMax=10"
# shellcheck disable=SC2086  # the options are words
if ! echo "cd $root/$project" | sftp -q -b - -P "$port" $options "$user@$host" > "$work/login" 2>&1; then
    tail -n 3 "$work/login" >&2
    fail "SourceForge does not let $user into $project. Is the public key in that account, and does the project belong to it?"
fi

to="$user@$host:$root/$project/$folder/"
for try in 1 2 3 4 5 6; do
    rsync --times --partial-dir=.part --timeout=300 --human-readable --stats -e "ssh -p $port $options" -- "$@" "$to" && break
    [[ $try -lt 6 ]] || fail 'the transfer broke off six times'
    echo "Try $try broke off. The next one continues with what is already there."
    sleep "$pause"
done
other=$(rsync --checksum --dry-run --out-format=%n -e "ssh -p $port $options" -- "$@" "$to")
[[ -z $other ]] || fail "SourceForge has other bytes than we do in: $other"

echo "The folder on SourceForge:"
rsync --list-only -e "ssh -p $port $options" "$to"
echo 'It has the same bytes as we do:'
for file; do echo "https://sourceforge.net/projects/$project/files/$folder/${file##*/}/download"; done
