# Mineurs — un dossier par coin

Chaque dossier à la racine contient **tous les fichiers de son coin** : code, installation Hive OS, tests et documentation.

Les missions et règles de l'agent spécialisé NVIDIA CUDA/HiveOS sont définies
dans [AGENTS.md](AGENTS.md) : compatibilité, versions, validation et publication.

| Coin | Dossier | Statut |
| --- | --- | --- |
| PowMachina / POWM | [POWM/](POWM/) | NVIDIA 580+ · MachinaHash-G · [Flight Sheet mainnet](POWM/Flight-Sheet-POWM-Mainnet.json) · [Préversion](https://github.com/Driccine/hiveos-custom-miners/releases/tag/powm-v1.0.0-hive.1) · Calcul GPU et shares à valider sur rig |
| RigorChain / ORU | [ORU/](ORU/) | Code PoW indépendant de référence en développement ; pas encore de mineur GPU Hive OS complet |
| Quantus / QTC | [QTC/](QTC/) | Wrapper Hive OS expérimental ; binaire `quantus-miner` non inclus |
| Daler / DLR | [DLR/](DLR/) | Custom Miner NVIDIA pour Crypto Connection, test des shares sur rig à confirmer · [Archive HiveOS](https://raw.githubusercontent.com/Driccine/hiveos-custom-miners/680bdcc7a50db6c8e3bb80152ec8790b5fb6f3ce/DLR/dlr-cc-1.0.0.tar.gz) |
| Neural Engine Byte / NEB | [NEB/](NEB/) | Aria Energy NVIDIA et package officiel pour HiveOS · téléchargement avec vérification SHA-256 |
| Nember / NEMB | [NEMB/](NEMB/) | [Archive CUDA 12.4](https://github.com/Driccine/hiveos-custom-miners/releases/download/nember-v1.2.7-hive.1/nember-gpu-1.2.7_hive.1.tar.gz) · [Archive CUDA 12.8 / RTX 50xx](https://github.com/Driccine/hiveos-custom-miners/releases/download/nember-v1.2.7-cuda12.8-hive.1/nember-gpu-1.2.7_cuda12.8_hive.1.tar.gz) · [Flight Sheet CUDA 12.4](NEMB/FLIGHT-SHEET.md) · [Flight Sheet Blackwell](NEMB/FLIGHT-SHEET-CUDA128.md) · Releases publiées ; GPU/shares Blackwell à valider |
| Z0 / QPoW | [Z0/](Z0/) | NVIDIA Vulkan et CUDA · Débit par GPU · [Flight Sheet](Z0/Flight-Sheet-Z0.json) · [Release expérimentale](https://github.com/Driccine/hiveos-custom-miners/releases/tag/z0-v1.0.0-hive.3) |
| Shbeeb / SHBC | [SHBC/](SHBC/) | Moteur officiel CUDA, pool HTTPS public, runtime privé et statistiques par GPU · [Flight Sheet](SHBC/Flight-Sheet-SHBC.json) · [Release expérimentale](https://github.com/Driccine/hiveos-custom-miners/releases/tag/shbc-v0.1.0-hive.2) · Calcul GPU et shares à valider sur rig |

| Blokun / BLUN | [BLUN/](BLUN/) | Prototype CUDA Argon2id multi-GPU ; compilation et parité GPU à valider ; passerelle Nostr expérimentale mono-bloc ; package HiveOS non disponible |

## Structure

```text
.
├── BLUN/
│   ├── README.md
│   ├── build.sh
│   └── src/
├── DLR/
│   ├── README.md
│   ├── dlr-cc-1.0.0.tar.gz
│   └── hiveos/
├── NEB/
│   ├── README.md
│   └── download-hiveos.sh
├── NEMB/
│   ├── README.md
│   ├── FLIGHT-SHEET.md
│   └── hiveos/
├── ORU/
│   ├── README.md
│   ├── src/
│   ├── tests/
│   └── hiveos/
├── QTC/
│   ├── README.md
│   ├── hiveos/
│   └── tools/
├── Z0/
│   ├── README.md
│   ├── Flight-Sheet-Z0.json
│   └── hiveos/
└── README.md
```

**Règle :** un nouveau coin = un nouveau dossier à la racine ; aucun mélange de ses fichiers dans les autres dossiers.

Ce dépôt ne redistribue aucun mineur commercial tiers. Les modules en développement ne sont pas annoncés comme prêts à miner.

Le dossier NEMB/ est la référence pour les nouveaux développements Nember. L’ancien chemin nember-gpu/ est conservé temporairement pour ne pas casser les liens existants. Les releases sont identifiées par le ticker et la version.
