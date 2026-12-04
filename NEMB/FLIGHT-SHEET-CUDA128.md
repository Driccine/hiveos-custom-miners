# Flight Sheet NEMB — RTX 5060 Ti / Blackwell, CUDA 12.8

Profil `1.2.7_cuda12.8_hive.1`, binaire officiel Nember 1.2.7 CUDA 12.8.1.
Le code machine `sm_120` a été inspecté dans le binaire ; le minage réel sur
la 5060 Ti et les shares de ce profil restent à valider sur le rig.

## Choisir la bonne Flight Sheet

Pour un rig mixte RTX 20xx/30xx/40xx/50xx tel que `Ring_GPU_01`, ce profil garde
les architectures précédentes et ajoute Blackwell. Il nécessite un pilote
compatible avec CUDA 12.8.1 et avec la carte concernée.

Si la Flight Sheet actuelle est partagée avec d'autres rigs, la **dupliquer** sous
le nom `NEMB - Officielle SOLO - CUDA 12.8 - Blackwell`, puis appliquer la copie
uniquement au rig concerné. Les rigs au pilote 550.142 gardent le profil CUDA 12.4.

## Champs à copier

| Champ | Valeur |
| --- | --- |
| Coin | `NEMB` |
| Wallet | Ton adresse de réception NEMB |
| Pool | `Configure in miner` |
| Miner | `Custom` |
| Miner name | `nember-gpu` |
| Hash algorithm | `emberpow` |
| Wallet and worker template | `%WAL%.%WORKER_NAME%` |
| Pool URL | `pool.nember.org:6364` |
| Pass | Vide ou `x` ; non utilisé par cette intégration |

**Installation URL** — [release publiée](https://github.com/Driccine/hiveos-custom-miners/releases/tag/nember-v1.2.7-cuda12.8-hive.1),
téléchargement et empreinte vérifiés :

```text
https://github.com/Driccine/hiveos-custom-miners/releases/download/nember-v1.2.7-cuda12.8-hive.1/nember-gpu-1.2.7_cuda12.8_hive.1.tar.gz
```

SHA-256 : `af8ce10cbd8d34c8caeaae4ea238a697a24c452c8f2eb31320e5d03b617a3687`.
Le [workflow de publication](https://github.com/Driccine/hiveos-custom-miners/actions/runs/47424220081)
a réussi. Le minage sur la 5060 Ti reste à valider sur le rig.

**Extra config arguments :**

```text
--gpu-load 100 --tstop 75 --tstart 65
```

Le wrapper lance toutes les cartes NVIDIA disponibles par défaut (`-U`).
Les options de pool et d'API sont gérées par l'intégration. L'API est locale,
en lecture seule. La pool officielle fonctionne en **SOLO**.

## Pilote et système

- GLIBC minimale du binaire officiel inspecté : **2.29**.
- Pour la RTX 5060 Ti, NVIDIA liste la carte dans le pilote Linux **570.153.02** ;
  une version plus récente compatible convient également.
- Le seuil générique CUDA 12.8.1 de 570.124.06 ne suffit pas à lui seul à établir
  la reconnaissance de cette carte.
- Blackwell exige la variante **Open** des modules noyau NVIDIA sous Linux.
- Cette archive ne modifie aucun pilote, module noyau, overclock ou power limit.

Le pilote 550.142 d'un autre rig ne permet pas de déduire le pilote actuel de
`Ring_GPU_01`. Pour vérifier sur ce rig :

```bash
nvidia-smi --query-gpu=index,name,driver_version,pci.bus_id --format=csv
cat /proc/driver/nvidia/version
```

## Vérification après application

Ouvrir la console du miner et contrôler la génération du DAG, un hashrate
non nul pour la 5060 Ti et la réception de shares acceptées. Pour rapprocher
les indices du miner des cartes physiques :

```bash
/hive/miners/custom/nember-gpu/vendor/nember-miner -U --list-devices
```

Comparer les bus PCI : les indices `cu0`, `cu1` du miner ne correspondent pas
nécessairement à l'ordre de `nvidia-smi`. Une share acceptée prouve le travail
soumis ; elle ne correspond pas à un bloc trouvé ni à un paiement SOLO.

## Références

- [NVIDIA : RTX 5060 Ti, Compute Capability 12.0](https://developer.nvidia.com/cuda/gpus).
- [NVIDIA 570.153.02 : cartes prises en charge](https://download.nvidia.com/XFree86/Linux-x86_64/570.153.02/README/supportedchips.html).
- [NVIDIA : modules noyau Open requis pour Blackwell](https://download.nvidia.com/XFree86/Linux-x86_64/570.144/README/kernel_open.html).
- [Release officielle Nember utilisée](https://github.com/nember-coin/nember-miner/releases/tag/v1.2.7-mainnet).
