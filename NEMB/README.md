# Nember (NEMB) — NVIDIA CUDA et HiveOS

Intégration du miner officiel **Nember 1.2.7**, au commit épinglé
[`f73165a8da4d3ab8bfb6cd893684494f4b3ec545`](https://github.com/nember-coin/nember-miner/tree/f73165a8da4d3ab8bfb6cd893684494f4b3ec545).
Deux profils permettent de conserver le build CUDA 12.4 pour les anciens pilotes
et d'utiliser CUDA 12.8 sur un rig comprenant une RTX 50xx. L'algorithme EmberPow
et les kernels restent ceux de Nember.

## Choisir le profil

| Élément | CUDA 12.4 | CUDA 12.8 / Blackwell |
| --- | --- | --- |
| Version HiveOS | `1.2.7_hive.1` | `1.2.7_cuda12.8_hive.1` |
| Fabrication | Recompilation du source avec CUDA 12.4.1 | Intégration du binaire officiel CUDA 12.8.1, empreintes vérifiées |
| Familles ciblées | RTX 20xx, 30xx, 40xx | RTX 20xx, 30xx, 40xx et 50xx ; `sm_120` inspecté |
| Pilote Linux | Profil destiné au pilote `550.142` ; base CUDA `550.54.15` | Pour la RTX 5060 Ti : `570.153.02` est une version vérifiée dans la liste NVIDIA, ou une version ultérieure compatible |
| Module noyau NVIDIA | Selon le matériel et le pilote | Variante **Open** obligatoire pour Blackwell |
| GLIBC minimale mesurée | `2.29` | `2.29` |
| Flight Sheet | [Profil CUDA 12.4](FLIGHT-SHEET.md) | [Profil CUDA 12.8 / RTX 5060 Ti](FLIGHT-SHEET-CUDA128.md) |
| Notes | [Release CUDA 12.4](RELEASE-NOTES.md) | [Release CUDA 12.8](RELEASE-NOTES-CUDA128.md) |

Le profil CUDA 12.4 ne prend pas en charge les RTX 50xx. Le miner utilise NVRTC
pendant le minage : le numéro majeur CUDA seul ne suffit pas à garantir la
compatibilité avec un pilote. Pour un rig mixte comportant une 5060 Ti, utiliser
le profil CUDA 12.8 et un pilote prenant en charge toutes ses cartes.

Si une Flight Sheet est partagée avec d'autres rigs, la dupliquer avant de changer
de profil. Aucun pilote, overclock ou power limit n'est modifié par ces archives.
Le pilote réellement installé doit être lu sur le rig concerné.

## Installation et Flight Sheets

- **CUDA 12.4 publiée :** [archive HiveOS](https://github.com/Driccine/hiveos-custom-miners/releases/download/nember-v1.2.7-hive.1/nember-gpu-1.2.7_hive.1.tar.gz), [release](https://github.com/Driccine/hiveos-custom-miners/releases/tag/nember-v1.2.7-hive.1) et [Flight Sheet](FLIGHT-SHEET.md).
- **CUDA 12.8 publiée :** [archive HiveOS pour Blackwell](https://github.com/Driccine/hiveos-custom-miners/releases/download/nember-v1.2.7-cuda12.8-hive.1/nember-gpu-1.2.7_cuda12.8_hive.1.tar.gz), [release](https://github.com/Driccine/hiveos-custom-miners/releases/tag/nember-v1.2.7-cuda12.8-hive.1) et [Flight Sheet complète](FLIGHT-SHEET-CUDA128.md). Le [workflow de publication](https://github.com/Driccine/hiveos-custom-miners/actions/runs/47424220081) a réussi ; le téléchargement HTTP 200 et le SHA-256 de l'archive publiée ont été vérifiés.

Les deux profils utilisent `nember-gpu`, l'algorithme `emberpow`, le wallet
personnel de l'utilisateur et la pool officielle **SOLO** `pool.nember.org:6364`.
L'API de statistiques est limitée à `127.0.0.1:3333`, en lecture seule.
L'intégration ne contient aucun wallet de développement et n'ajoute aucun frais.
Les shares acceptées ne constituent pas une rémunération proportionnelle régulière
sur une pool SOLO.

## Suivre le réseau et les blocs

L'[explorateur officiel](https://explorer.nember.org/) est référencé dans le
[README du nœud Nember](https://github.com/nember-coin/nember/blob/befd656e1b925468eb09bceba29cbdf59618242a/README.md).
Sa [documentation](https://github.com/nember-coin/nember/blob/befd656e1b925468eb09bceba29cbdf59618242a/contrib/explorer/README.md)
décrit le suivi des blocs, transactions et adresses, ainsi que la répartition des
1 000 derniers blocs par tag de pool ou adresse. Les fonctions par adresse
dépendent de l'activation de l'index correspondant. L'adresse Stratum de la pool
ne constitue pas, à elle seule, une adresse de dashboard web.

## Organisation

| Chemin | Rôle |
| --- | --- |
| `hiveos/` | Manifest, configuration, démarrage, statistiques et assemblage des deux profils |
| `build/` | Recompilation CUDA 12.4, préparation officielle CUDA 12.8 et contrôles de release |
| `tests/` | Configuration, statistiques et packaging, sans GPU |
| `FLIGHT-SHEET.md` | Configuration de la pool officielle en CUDA 12.4 |
| `FLIGHT-SHEET-CUDA128.md` | Configuration du rig Blackwell et vérification du pilote |
| `RELEASE-NOTES*.md` | Contenu et limites de chaque release |
| `../.github/workflows/nember-release.yml` | Build et publication CUDA 12.4 |
| `../.github/workflows/nember-blackwell-release.yml` | Vérification et publication CUDA 12.8 |

## Validation

Les tests sans GPU vérifient la configuration HiveOS, l'adresse de paiement,
les arguments, l'arrêt du processus, les statistiques et les deux profils de
packaging. Chaque release contient les sources correspondantes, les métadonnées,
les rapports de contrôle et les empreintes SHA-256.

Le workflow CUDA 12.4 recompile le source épinglé et exécute les vecteurs CPU
EmberPow. Le workflow CUDA 12.8 vérifie les empreintes du binaire officiel,
exécute ses commandes d'aide/version, inspecte les dépendances, la GLIBC et le
code machine `sm_120`, puis l'intègre dans HiveOS. Il ne recompile pas le miner
et ne réexécute pas les vecteurs CPU EmberPow.

**Releases expérimentales :** aucun GPU de rig n'est disponible sur le runner.
Les contrôles de fabrication ne valident pas la génération du DAG, le minage
réel, la stabilité ni les shares acceptées sur la 5060 Ti. Ces étapes restent à
contrôler sur le rig après installation du profil CUDA 12.8.

## Fabriquer les archives

Pour recompiler le profil CUDA 12.4, voir [build/README.md](build/README.md), puis :

```bash
bash NEMB/hiveos/build-package.sh /chemin/archive-cuda12.4.tar.gz SHA256 /chemin/sortie
```

Pour préparer le profil CUDA 12.8 à partir du binaire officiel épinglé :

```bash
bash NEMB/build/prepare-cuda128.sh /chemin/preparation
bash NEMB/hiveos/build-package.sh /chemin/preparation/nember-miner-1.2.7-cuda12.8.1-linux-x86_64.tar.gz SHA256 /chemin/sortie cuda128
```

Remplacer `SHA256` par l'empreinte de l'archive préparée. Les vérifications du
script de préparation imposent séparément les empreintes de l'archive officielle
et de son binaire. Les métadonnées doivent correspondre au profil demandé ; les
deux variantes ne sont pas interchangeables sous le même numéro de version.

## Sources et licences

- [Miner Nember officiel et pool](https://github.com/nember-coin/nember-miner/blob/f73165a8da4d3ab8bfb6cd893684494f4b3ec545/README.md).
- [Release officielle Nember utilisée pour CUDA 12.8](https://github.com/nember-coin/nember-miner/releases/tag/v1.2.7-mainnet).
- [NVIDIA : Compute Capability des GPU](https://developer.nvidia.com/cuda/gpus).
- [NVIDIA 570.153.02 : cartes prises en charge](https://download.nvidia.com/XFree86/Linux-x86_64/570.153.02/README/supportedchips.html).
- [NVIDIA : modules noyau Open requis pour Blackwell](https://download.nvidia.com/XFree86/Linux-x86_64/570.144/README/kernel_open.html).
- [Limites de la compatibilité CUDA et du PTX](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html).

Le code amont est sous GPL-3.0. Les licences du miner, d'Ethash et des composants
CUDA concernés accompagnent le binaire ; le source épinglé et la recette sont
fournis en archive séparée. Les dépendances téléchargées par Hunter restent
fixées par la configuration amont. L'ancien dossier `nember-gpu/` est historique ;
les développements de ce coin se font dans `NEMB/`.
