# TCASH (TCSH) pour HiveOS NVIDIA

**0.5.0_hive.1 · Version expérimentale** pour les RTX 20, 30 et 40. Le solveur TCASH est recompilé à partir des sources en CUDA 12.4. Les essais hors ligne utilisent des données de test. La vitesse réelle, la connexion au réseau principal et les shares acceptées doivent être vérifiées sur un rig.

[Télécharger la fiche de vol](https://github.com/Driccine/hiveos-custom-miners/releases/download/tcsh-v0.5.0-hive.1/Flight-Sheet-TCSH.json) · [Archive et empreintes](https://github.com/Driccine/hiveos-custom-miners/releases/tag/tcsh-v0.5.0-hive.1) · [Pool officielle](https://pool.tcash.one/)

## Premier essai

1. Dans **Wallets**, ajoute la monnaie personnalisée **TCSH** et une adresse publique de réception du Mainnet. Privilégie une adresse `tcpq1…`. La pool accepte également les adresses unifiées `tcu1…` compatibles. Garde tes clés et tes mots de récupération hors du rig. Si ton antivirus signale un logiciel de portefeuille, laisse-le bloqué.
2. Dans **Flight Sheets**, importe **Flight-Sheet-TCSH.json**. Sélectionne ce wallet dans la fiche et vérifie le nom du worker. Utilise uniquement des lettres, chiffres, tirets ou underscores.
3. Applique d’abord la fiche sur un seul rig. Pour limiter le test à une carte, remplace `--devices all` par `--devices 0`. La numérotation correspond à `nvidia-smi`. Pour plusieurs cartes, utilise par exemple `--devices 0,2,3`.
4. Dans la console, vérifie le début et la fin de l’adresse, la ligne `CUDA self-test OK` pour chaque GPU, puis `Share accepted`. Recherche l’adresse dans [Miners](https://pool.tcash.one/miners). Une soumission seule ne prouve pas l’acceptation.
5. Contrôle les premières rémunérations sur la [page de paiement](https://pool.tcash.one/payments). Au lancement, la pool annonce 0 % de frais, 100 blocs de maturité et un paiement minimum de 0,05 TCSH. Aucun frais développeur ni redirection de paiement dans cette intégration.

## Saisie manuelle

| Champ | Valeur |
| --- | --- |
| Coin | `TCSH` |
| Pool | Configure in miner |
| Miner | Custom |
| Miner name | `tcsh-gpu` |
| Installation URL | `https://github.com/Driccine/hiveos-custom-miners/releases/download/tcsh-v0.5.0-hive.1/tcsh-gpu-0.5.0_hive.1.tar.gz` |
| Hash algorithm | `equihash` |
| Wallet and worker template | `%WAL%.%WORKER_NAME%` |
| Pool URL | `stratum+tcp://pool.tcash.one:3334` |
| Pass | `x` |
| Extra config arguments | `--devices all` |

Le libellé HiveOS est `equihash`. Le calcul est fixé à Equihash (200,9) avec le hachage de liste BLAKE3 propre à TCASH. Le mot de passe Stratum est toujours `x`. La connexion TCP de la pool est en clair. Utilise uniquement une adresse publique. Le mineur ne crée aucun wallet, ne lance aucun nœud et ne modifie ni pilotes, ni fréquences, ni limites de puissance.

## Vérification et dépannage

Dans le shell du rig, après application de la fiche, consulte les données de fonctionnement.

```bash
nvidia-smi
tail -n 50 /var/log/miner/custom/tcsh-gpu.log
cat /hive/miners/custom/tcsh-gpu/status.json
```

Le débit local est calculé sur les solutions des 60 dernières secondes. Les compteurs de shares augmentent uniquement après réponse de la pool. Les tableaux `indices`, `accepted` et `rejected` de `status.json` suivent l’ordre des cartes. Les bus PCI, températures, ventilateurs et puissances proviennent de nvidia-smi lorsqu’ils sont disponibles. Les données périmées sont écartées après 35 secondes.

Après arrêt du mineur, contrôle hors connexion du moteur et de la configuration existante.

```bash
cd /hive/miners/custom/tcsh-gpu
sha256sum -c worker.sha256
bash h-check.sh
```

- **Pool refused**. Vérifie que le wallet est sur Mainnet et que le suffixe du worker est valide. Le test local vérifie le format. La pool valide l’adresse.
- **No matching GPU**. Vérifie `nvidia-smi`, les indices choisis et la présence de `libcuda.so.1`. Une version de pilote compatible CUDA 12.4 est requise. La cible de départ est 550.142.
- **GLIBC**. Le mode `--backend auto` tente d’abord le binaire natif. En cas d’échec de son inventaire, il utilise le pilote CUDA depuis Python et charge les mêmes noyaux compilés. Pour le forcer, utilise `--devices all --backend driver`. La variante Python requiert ctypes. Aucun remplacement de GLIBC.
- **Shares rejetées**. Arrête le rig en cas de rejets répétés et contrôle sa stabilité. Le client quitte la session après cinq rejets consécutifs. HiveOS peut le relancer. La pool peut bannir temporairement toute l’IP en cas de trop nombreux rejets.
- **RTX 50**. Pas de code SM 120 dans cette version.

## Construction et provenance

Linux x86-64, Python 3.8 ou plus récent, Bash, pilote NVIDIA et nvidia-smi. Aucun Toolkit CUDA à installer sur le rig. L’hôte C++ compilé sur Ubuntu 22.04 utilise GLIBC 2.34, GLIBCXX 3.4.21 et CXXABI 1.3.9. Les noyaux SASS ciblent SM 75, 80, 86 et 89, sans PTX ni NVRTC. Le paquet n’utilise aucun exécutable de TCASH Desktop téléchargé.

- [Source TCASH Desktop](https://git.tcash.one/tcash/tcash-desktop/commit/83bced4d33ae75f40127651b8c1bb8c4e8d3cfd6) épinglée à `83bced4d33ae75f40127651b8c1bb8c4e8d3cfd6`, avec contrôles dans `upstream.sha256`. Solveur CUDA-DJEZO GPL-3.0 et mentions des auteurs dans `rebuild/build/source/vendor/cuda_djezo/`. Le code source correspondant, les licences et le script de compilation sont inclus dans le paquet. Les scripts de cette intégration sont distribués sous GPL-3.0.
- [CUDA 12.4.1](https://developer.download.nvidia.com/compute/cuda/redist/redistrib_12.4.1.json) avec NVCC 12.4.131 et archives NVIDIA vérifiées par SHA-256. Cette compilation cible les anciens pilotes, indépendamment de la version de TCASH Desktop.
- [Protocole GPU](https://www.tcash.one/docs/mining/gpu) et [configuration Stratum](https://pool.tcash.one/getting_started). Le client valide les preuves candidates avant l’envoi. Les anciens jobs sont ignorés.
- Les tests utilisent une preuve Equihash calculée hors ligne sur l’en-tête public de test V1. La simulation CUDA contrôle les échanges avec le pilote et les dimensions des kernels. Elle ne mesure aucune performance et reste exclue de l’archive.

Pour reconstruire depuis ce dossier sur Ubuntu 22.04 avec Git, curl, tar, xz, g++, Python 3 et les utilitaires GNU, exécute les commandes suivantes.

```bash
bash build.sh
python3 -B -m unittest discover -s tests -v
bash tests/abi.sh
bash package.sh
cd dist
sha256sum -c SHA256SUMS
```

Pour recompiler le moteur depuis les sources livrées dans l’archive, lance `bash rebuild/build.sh` depuis le répertoire extrait. Le script télécharge uniquement les composants du compilateur NVIDIA si les sources sont déjà présentes.

