# Flight Sheet NEMB — pool officielle SOLO

Profil NVIDIA CUDA 12.4.1, intégration `1.2.7_hive.1`.
Archive expérimentale : premier essai sur un rig, validation des shares requise.

## Flight Sheet

| Champ | Valeur |
| --- | --- |
| Nom | `NEMB - Officielle SOLO - CUDA 12.4` |
| Coin | `NEMB` |
| Wallet | Ton adresse de réception NEMB ; ne pas utiliser une adresse MCA |
| Pool | `Configure in miner` |
| Miner | `Custom` |

## Setup Miner Config

| Champ | Valeur |
| --- | --- |
| Miner name | `nember-gpu` |
| Hash algorithm | `emberpow` |
| Wallet and worker template | `%WAL%.%WORKER_NAME%` |
| Pool URL | `pool.nember.org:6364` |
| Pass | `x` ou vide ; non utilisé par cette intégration de la pool officielle |

**Installation URL** — correspond à la release `nember-v1.2.7-hive.1`.
[La release est publiée](https://github.com/Driccine/hiveos-custom-miners/releases/tag/nember-v1.2.7-hive.1) et le téléchargement a été vérifié.
Le binaire demande une GLIBC **2.29 ou plus récente**. Les tests GPU et shares restent à effectuer.

```text
https://github.com/Driccine/hiveos-custom-miners/releases/download/nember-v1.2.7-hive.1/nember-gpu-1.2.7_hive.1.tar.gz
```

**Extra config arguments :**

```text
--gpu-load 100 --tstop 75 --tstart 65
```

L'API locale et le mode NVIDIA sont configurés par l'intégration. Ne pas ajouter
une deuxième option de pool ou d'API dans les arguments supplémentaires.
Le worker est transmis à la pool avec l'adresse NEMB ; aucun wallet n'est inclus
par défaut dans le package.

## Vérification après installation

- Ouvrir la console du miner : vérifier la version, les GPU et la génération du DAG.
- Contrôler que la pool et l'adresse affichées correspondent à cette fiche et à ton wallet.
- Vérifier les hashrates, les compteurs de shares et l'absence de rejets systématiques.
- Sur [pool.nember.org](https://pool.nember.org/), retrouver le worker avec ton adresse publique.

La pool officielle est en **SOLO**. Les blocs trouvés sont payés à leur auteur ;
les shares servent à constater le travail et ne garantissent pas des paiements réguliers.
Cette version ne change pas les réglages d'overclock de HiveOS et ne cible pas les RTX 50xx.

Source de l'endpoint et du mode SOLO :
[README officiel Nember](https://github.com/nember-coin/nember-miner/blob/f73165a8da4d3ab8bfb6cd893684494f4b3ec545/README.md).
