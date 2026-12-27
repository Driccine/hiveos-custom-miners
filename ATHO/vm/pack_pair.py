"""Build the in-package pairing helper from the same checked code as atho-link.sh."""
from pathlib import Path
import sys

template = Path("vm/link.in").read_text()
start = template.index("  rig)\n")
header = template[:template.index("case $")]
source = template[start:]
before = source[:source.index("    url=https://")]
after = source[source.index("    cd athosolo\n"):]
script = header + r'''base=$(cd -P -- "$(dirname -- "$0")" && pwd)
[[ $# == 1 ]] || die 'Utilisation : bash h-pair.sh utilisateur@IPv4_VM'
[[ -s $base/vm-mode && -s $base/wallet.txt ]] || die 'Appliquer la fiche ATHO VM multi-GPU avant cette commande.'
read -r mode number extra < "$base/vm-mode"
[[ $mode == vm && -n $number && -z $extra ]] || die 'Utiliser la fiche VM multi-GPU.'
set -- rig "$1" "$number"
case "$1" in
''' + before.replace("in curl scp sha256sum tar", "in scp") + r'''    mkdir athosolo
    cp "$base"/{runtime.py,bridge.py,h-config.sh} athosolo/
    ln -s "$base/bin" athosolo/bin
''' + after
for tag, name in [("@PROBE@","probe.py"),("@REMOTE@","remote.py")]:
    script = script.replace(tag, (Path("vm")/name).read_text().rstrip())
guard = '''    cmp -s wallet.txt "$base/wallet.txt" && cmp -s vm-mode "$base/vm-mode" || die 'Adresse ou fiche différente du profil de la VM.'
'''
script = script.replace("    if [[ ! -e $dir/rig.json ]];",guard+"    if [[ ! -e $dir/rig.json ]];")
script = script.replace("Tu peux importer la fiche VM. Aucun mineur en cours n’a été arrêté.",
                        "Profil vérifié. Le mineur en attente le récupère automatiquement.")
assert "cmp -s wallet.txt" in script and "@DIGEST@" not in script and "url=https" not in script
out = Path(sys.argv[1])/"h-pair.sh"
out.write_text(script)
out.chmod(0o755)
