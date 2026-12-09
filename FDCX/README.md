# FearDC sur HiveOS

Ce paquet expérimental compile FDCXMiner 0.20.1 pour Linux x86-64 avec son API de télémétrie. Le minage utilise OpenCL et demande au moins 6 Go de VRAM par carte. Les RTX NVIDIA ont besoin du pilote OpenCL et de libOpenCL.so.1. Le mineur utilise les réglages GPU existants du rig. Aucun frais ajouté par cette intégration.

## Flight Sheet

Importe Flight-Sheet-FDCX.json et sélectionne ton wallet FDCX mainnet, dont l’adresse publique commence par fdcx1. Applique la fiche à ton rig. Tu peux aussi saisir ces champs dans HiveOS.

| Champ | Valeur |
|---|---|
| Coin | FDCX |
| Pool | Configure in miner |
| Miner | Custom |
| Miner name | fdcx-gpu |
| Installation URL | https://github.com/Driccine/hiveos-custom-miners/releases/download/fdcx-v0.20.1-hive.1/fdcx-gpu-0.20.1_hive.1.tar.gz |
| Hash algorithm | fdcxhash |
| Wallet and worker template | %WAL%.%WORKER_NAME% |
| Pool URL | stratum+tcp://pool.feardc.net:3330 |
| Pass | x |
| Extra config arguments | laisser vide pour utiliser toutes les cartes dédiées |

Le nom du worker est ajouté après l’adresse. Pour choisir les cartes, utilise par exemple `--cl-devices 0 2` avec les indices affichés par `/hive/miners/custom/fdcx-gpu/fdcxminer --list-devices`. Le mineur accepte aussi `--cl-low-cpu`.

## Vérification

Au démarrage, chaque carte construit son DAG en mémoire. HiveOS lit ensuite la vitesse individuelle en H/s, le bus PCI, les capteurs rapportés par le mineur et les compteurs de shares. L’API JSON-RPC écoute en lecture seule sur 127.0.0.1, port 17330 par défaut. Quand l’API est indisponible, la statistique renvoyée est nulle. Le journal est disponible dans HiveOS et dans `/var/log/miner/custom/fdcx-gpu.log` par défaut. Sur la pool, recherche ton adresse publique pour contrôler les shares et le paiement.

- [Pool et paiements](https://miner.feardc.net/)
- [Guide officiel de connexion](https://miner.feardc.net/start.php)
- [Mineur amont](https://github.com/fdcx-chain/fdcx-miner/tree/b12e693ac9cd247f017f6002f7201660b4064052)

## Compilation et vérifications

La release est construite sous Debian 11 amd64 avec GCC 10, Boost 1.74 statique, jsoncpp 1.9.8 statique et l’API OpenCL du système. La compilation utilise le commit amont b12e693ac9cd247f017f6002f7201660b4064052 et son sous-module fdcx-hash 413684a50c87b740e702db44eae513e89ff96769. La CI vérifie la version, les symboles GLIBC (maximum autorisé 2.31), les dépendances, les hooks, les arguments du processus et la télémétrie avec un serveur de test. La validation des kernels et des shares requiert un rig physique. Le fichier SHA256SUMS accompagne les assets.

Sur Debian 11, installe build-essential, cmake, git, curl, ca-certificates, python3, libboost-system-dev, libboost-filesystem-dev, libboost-thread-dev et ocl-icd-opencl-dev, puis lance depuis la racine du dépôt :

```bash
git clone --branch 0.20.1 --recurse-submodules https://github.com/fdcx-chain/fdcx-miner.git upstream-fdcx
bash FDCX/compile.sh upstream-fdcx build-fdcx
bash FDCX/package.sh upstream-fdcx build-fdcx dist-fdcx
```
