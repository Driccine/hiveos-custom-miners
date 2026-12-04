# Recompilation NVIDIA pour HiveOS

Ce profil recompile le miner officiel **1.2.7** au commit
`f73165a8da4d3ab8bfb6cd893684494f4b3ec545` avec **CUDA 12.4 Update 1**
sur **Ubuntu 20.04**, pour les rigs utilisant le pilote **550.142**.
Le code EmberPow reste celui de l'amont. OpenCL et le minage CPU sont désactivés.

## Exécution

Depuis la racine du dépôt, sur un hôte Docker Linux x86-64 :

```bash
mkdir -p NEMB/dist
docker run --rm \
  -v "$PWD:/repo:ro" \
  -v "$PWD/NEMB/dist:/output" \
  nvidia/cuda:12.4.1-devel-ubuntu20.04@sha256:c5144b2bf43b85a7f152dd251199167530d617cf15e215edc9054ff37a472695 \
  bash /repo/NEMB/build/build-cuda.sh /output
```

Le runner ne nécessite pas de GPU pour compiler et exécuter les vecteurs
EmberPow CPU fournis par l'amont. Il doit pouvoir télécharger le dépôt, ses
sous-modules et les dépendances Hunter. Les sources sont fixées à un commit,
les versions des outils et paquets sont enregistrées dans les résultats ;
cela ne constitue pas une garantie de binaires identiques octet par octet.

Le script produit :

- `nember-miner-1.2.7-cuda12.4.1-linux-x86_64.tar.gz` : binaire et licences ;
- `nember-source-1.2.7.tar.gz` : sources, sous-modules et recette de build ;
- `BUILD.json`, `ABI.txt`, les résultats des vecteurs et les inventaires de dépendances ;
- `SOURCE-BUILD-SHA256SUMS.txt` : empreintes des deux archives.

L'archive binaire est l'entrée du script `NEMB/hiveos/build-package.sh` ;
elle n'est pas directement une archive Custom Miner HiveOS.

## Contrôles effectués par le script

- Tag amont conforme au commit contrôlé et sous-modules conformes aux gitlinks.
- Compilation CUDA et API activées, OpenCL désactivé.
- Vecteurs EmberPow amont et commandes `--version` / `--help` exécutés sans GPU.
- Absence de bibliothèque manquante ou de dépendance dynamique au toolkit CUDA.
- Symboles GLIBC exigés au plus en version 2.31.
- Présence de code machine `sm_75`, `sm_80`, `sm_86`, `sm_89`.

Le binaire embarque NVRTC statiquement et compile aussi ses kernels en PTX
à l'exécution. La compilation en CUDA 12.4 évite de demander au pilote 550.142
de traiter du PTX généré par CUDA 12.8. NVIDIA associe CUDA 12.4 Update 1 au
pilote Linux 550.54.15 ou plus récent.

Les RTX 20xx, 30xx et 40xx sont les familles ciblées par ce profil.
Les RTX 50xx nécessitent un profil et un pilote distincts. Aucune compatibilité
de minage, performance ou share acceptée n'est prouvée avant un essai sur rig.

## Références

- [Workflow de build officiel](https://github.com/nember-coin/nember-miner/blob/f73165a8da4d3ab8bfb6cd893684494f4b3ec545/.github/workflows/build.yml)
- [Sélection des cibles CUDA](https://github.com/nember-coin/nember-miner/blob/f73165a8da4d3ab8bfb6cd893684494f4b3ec545/libethash-cuda/CMakeLists.txt)
- [Notes officielles CUDA 12.4 Update 1, tableau 3](https://docs.nvidia.com/cuda/archive/12.4.1/cuda-toolkit-release-notes/index.html)
