# QBQ sur HiveOS · 1.0.2_hive.2

Ce paquet NVIDIA mesure le travail réellement terminé par chaque carte dans le mineur QBQ. La ligne de chaque GPU dans HiveOS donne sa contribution en H/s pendant le dernier intervalle écoulé. La somme donne le débit du rig. Le tableau en console affiche aussi le nombre de hachages de l’intervalle et le cumul depuis le lancement.

## Flight Sheet

| Champ | Valeur |
|---|---|
| Coin | QBQ |
| Wallet | Adresse publique de réception du réseau utilisé |
| Pool | Configure in miner |
| Miner | Custom |
| Miner name | `qubiqoin` |
| Installation URL | `https://github.com/Driccine/hiveos-custom-miners/releases/download/qbq-v1.0.2-hive.2/qubiqoin-1.0.2_hive.2.tar.gz` |
| Hash algorithm | `kryptohash` |
| Wallet and worker template | `%WAL%` |
| Pool URL | URL HTTP(S) du nœud DNA synchronisé et accessible depuis le rig |
| Pass | `x` (ignoré) |
| Extra config arguments | `--backend cuda --report-interval 10` |

Conserver l’URL du nœud de la Flight Sheet en service. Si le DNA tourne sur Windows, utiliser l’IP LAN du PC avec son port API (40334 sur mainnet par défaut), ou l’URL du tunnel déjà en service. `127.0.0.1` dans HiveOS désigne le rig. L’option `--devices 0,2` sélectionne des indices CUDA. Par défaut toutes les cartes CUDA utilisables sont sélectionnées.

## Mesures

```bash
watch -n 2 /hive/miners/custom/qubiqoin/gpu-status
```

La première mesure arrive après le premier intervalle du mineur. Chaque lot CUDA terminé alimente le compteur du GPU qui l’a exécuté. Le débit utilise le temps écoulé commun aux cartes, y compris les attentes. Le mineur amont lance les lots successivement dans un processus unique. Son événement JSON `hashrate` utilise le temps de recherche active et peut donc différer du total effectif affiché dans Hive. Les compteurs de shares et de blocs proviennent des réponses du nœud et concernent le rig.

En attente de travail, en préparation ou en pause, les débits affichés passent à zéro à la mesure suivante. Un échantillon expiré ou appartenant à un processus arrêté est ignoré. Le bus PCI rattache la mesure à la carte HiveOS, indépendamment de l’ordre des indices CUDA ou NVIDIA. L’absence de télémétrie de température ou de ventilation laisse les mesures de hachages disponibles. Si deux cartes ont le même numéro de bus sur des domaines distincts, la console garde leurs adresses PCI complètes et le callback Hive évite une attribution ambiguë.

## Construction et validation

```bash
bash QBQ/build.sh dist
(cd dist && sha256sum -c qubiqoin-1.0.2_hive.2.tar.gz.sha256)
```

Le build Linux x86-64 requiert Rustup, Python 3 avec venv, Git, Bash, jq, binutils et un compilateur C. Il utilise Rust 1.98.0, les dépendances Cargo verrouillées, Zig 0.14.1 et cargo-zigbuild 0.24.1. La cible glibc est 2.31 pour HiveOS Ubuntu 20.04 et 22.04. L’installation sur le rig requiert Bash, Python 3.8+, les utilitaires HiveOS et un pilote NVIDIA utilisable. Le noyau PTX amont est en version 7.8, cible sm_75. Les mesures sur carte physique et la réception de shares sur une installation réelle restent à valider.

Source amont [qubiqoin/qubiqoin v1.0.2](https://github.com/qubiqoin/qubiqoin/tree/f8294bc6b2e0084b193dfb8dbf649d391b06a77dedcfbbc1f7efe944448efc44). Les modifications de mesure sont dans `per-gpu.patch` et `hive_gpu.rs`. L’adaptation HiveOS se trouve dans `hive-integration.patch` et `hiveos/`. Aucun frais ajouté. Licences MIT ou Apache-2.0 et NOTICE inclus dans le paquet.
