# SHBC — ShbeebHash NVIDIA pour HiveOS

**shbc-gpu 0.1.0_hive.2 · version expérimentale à valider sur un rig.**

Ce package intègre le moteur CUDA officiel SHBC dans HiveOS. Il utilise une installation
isolée, un processus par GPU identifié par son UUID, des erreurs visibles et des
statistiques par carte. La révision `hive.2` corrige l'attente CPU du moteur CUDA :
copie asynchrone du résultat dans un buffer hôte réutilisé, puis attente par événement
bloquant. Les kernels et les calculs ShbeebHash restent inchangés. Le source amont
original et le patch local sont inclus et vérifiés séparément.

[Release et téléchargements](https://github.com/Driccine/hiveos-custom-miners/releases/tag/shbc-v0.1.0-hive.2)
· [Dashboard SHBC](https://shbeebpool.com/coin/)
· [Guide officiel](https://shbeebcoin.com/mine)

## Fiche de vol

Importer `Flight-Sheet-SHBC.json`, puis choisir votre wallet SHBC dans HiveOS,
ou renseigner les champs suivants :

| Champ | Valeur |
|---|---|
| Coin | `SHBC` |
| Pool | `Configure in miner` |
| Miner | `Custom` |
| Miner name | `shbc-gpu` |
| Installation URL | `https://github.com/Driccine/hiveos-custom-miners/releases/download/shbc-v0.1.0-hive.2/shbc-gpu-0.1.0_hive.2.tar.gz` |
| Hash algorithm | `shbeebhash` |
| Wallet and worker template | `%WAL%.%WORKER_NAME%` |
| Pool URL | `https://shbeebpool.com/coin` |
| Pass | `public` |
| Extra config arguments | `--gpus all --batch 4096 --cpu-pause-ms 1` |

Le client officiel utilise **l'API HTTPS** de cette pool. Son autre service Stratum
sur le port 3340 nécessite un client différent. Ce package rejette une URL Stratum
avec un message explicite. Le mode `public` partage les récompenses entre les
mineurs ; `solo` doit être demandé explicitement. Les workers apparaissent sous
la forme `RingGPU01_g0`, `RingGPU01_g1`, etc.

Le champ Wallet reçoit une adresse publique SHBC mainnet, par exemple `shb1…`.
Le checksum de l'adresse est contrôlé. Aucune clé privée n'est demandée.
L'intégration n'ajoute pas de frais développeur. Le code de la pool officielle
épinglé avec le moteur indique des frais de pool de 2 % ; les conditions et
récompenses de la pool restent indépendantes de ce package.

## Premier démarrage

Le premier lancement télécharge **environ 860 Mo** de Python, CuPy, NumPy et des
bibliothèques CUDA privées, vérifiés par SHA-256. Prévoir **3 Go libres** et laisser
le journal ouvert pendant cette étape. Les prochains lancements réutilisent ces
fichiers. Le package ne modifie pas les pilotes, les fréquences, les limites de
puissance, le Python système ou la GLIBC du rig.

## Correctif du Load Average (LA)

La lecture synchrone d'un résultat CUDA pouvait occuper le CPU pendant l'exécution
des kernels, avec un worker par carte. Cette version utilise un événement CUDA
bloquant après une copie asynchrone vers de la mémoire hôte épinglée. Le même buffer
est réutilisé à chaque lot et n'est lu qu'après la fin de la copie. Cela conserve
les nonces, les cibles et les règles de validation du moteur officiel.

Les GPU démarrent à 2 secondes d'intervalle pour répartir les compilations et les
tests CPU initiaux. Les threads BLAS/OpenMP restent limités à 1 par worker, avec
une politique d'attente OpenMP passive.

Le profil par défaut ajoute **1 ms de pause après chaque lot**. Le paramètre peut
être ajusté sans réinstaller :

| Extra config | Effet |
|---|---|
| `--gpus all --batch 4096 --cpu-pause-ms 1` | Profil initial pour réduire la charge CPU |
| `--gpus all --batch 4096 --cpu-pause-ms 2` | Plus de repos entre les lots, si le LA reste élevé |
| `--gpus all --batch 4096 --cpu-pause-ms 0` | Aucune pause ajoutée ; l'attente CUDA reste bloquante |

La valeur est un entier entre 0 et 20 ms. Une pause plus longue peut réduire le
hashrate : comparer le débit et les shares acceptées, pas seulement le LA.
**Un LA autour de 2 est un objectif à mesurer sur le rig, pas une valeur garantie.**
Le LA tient aussi compte des autres processus et des attentes disque/pilote.

Après mise à jour, laisser 5 à 10 minutes au LA à 1 minute pour se stabiliser ; les
moyennes à 5 et 15 minutes gardent plus longtemps l'historique précédent. Le journal
affiche `CPU wait: blocking CUDA event; pause 1 ms per batch`.

Pour relever le contexte système sans modifier le rig :

```bash
uptime
nproc
vmstat 1 5
```

La première ligne de données de `vmstat` est une moyenne depuis le démarrage ; les
lignes suivantes montrent les intervalles récents. Un CPU peu occupé accompagné
de processus bloqués demande un diagnostic des entrées/sorties ou du pilote.

### Mise à jour depuis `hive.1`

Remplacer l'Installation URL par celle de `hive.2` ci-dessus, régler les Extra config
sur `--gpus all --batch 4096 --cpu-pause-ms 1`, puis réappliquer la fiche de vol.
L'ancienne release reste disponible. L'ancien fichier de configuration est accepté
avec la pause par défaut si le nouveau champ n'est pas encore présent.

## Contrôle du démarrage

Après application de la fiche de vol :

```bash
miner log
```

Le journal doit montrer successivement l'installation des dépendances, le lancement
de chaque GPU, `CUDA ... self-test passed`, puis `hashes/s` et des compteurs
`shares accepted` qui augmentent. Le message `Starting` indique seulement le
lancement du processus. `Actual hashing confirmed` nécessite une mesure de débit
positive. Sans mesure positive sous 180 secondes après lancement des workers, ou
si un worker quitte, le superviseur arrête les autres et renvoie une erreur visible.
HiveOS peut alors relancer le mineur.

L'ancien mineur `shbeeb-orco` et le package TCASH ont des noms différents : vérifier
que la fiche active sélectionne **shbc-gpu**. L'archive conserve un répertoire
unique `shbc-gpu/`, conforme au format custom de HiveOS.

## Sélection des cartes et diagnostic

Les indices sont ceux de `nvidia-smi`. Pour commencer sur une seule carte :

```text
--gpus 0 --batch 4096 --cpu-pause-ms 1
```

Pour plusieurs cartes : `--gpus 0,1,4,5 --batch 4096`. Le batch par défaut reste
modéré pour un rig mixte de cartes de 8 à 11 Go. Aucun gain de vitesse n'est promis.

Après `miner stop`, le benchmark vérifie le moteur contre la référence puis mesure
chaque carte sélectionnée, sans adresse de paiement ni connexion à la pool :

```bash
cd /hive/miners/custom/shbc-gpu
bash bench.sh --gpus 0 --seconds 15 --cpu-pause-ms 1
```

Pour tester toutes les cartes séquentiellement :

```bash
bash bench.sh --gpus all --seconds 15
```

Les scripts de diagnostic et la journalisation reprennent les principes utiles
observés dans [TCashMiner v1.0.0](https://github.com/gacanga/TCashMiner/releases/tag/v1.0.0).
Le code de son solveur Equihash/BLAKE3 n'est pas utilisé pour SHBC.

Contrôle des fichiers, dépendances et détection CUDA :

```bash
bash h-check.sh
tail -n 80 /var/log/miner/custom/shbc-gpu/shbc-gpu.log
```

`h-check.sh` peut réaliser le téléchargement initial si nécessaire. Il ne prouve
pas le calcul sur GPU ; le benchmark et le self-test exécutés sur le rig le vérifient.

## Statistiques et arrêt

- Hashrate en H/s par GPU ; conversion du total en kH/s pour `khs` HiveOS.
- GPU associés à leurs bus PCI physiques, même si les indices CUDA diffèrent.
- Shares acceptées et rejetées réelles du moteur officiel ; les blocs trouvés sont
  comptés séparément dans ses fichiers JSON et ne gonflent pas le compteur `shares`.
- Température, ventilateur et puissance issus de HiveOS ou `nvidia-smi` quand disponibles.
- Données de débit périmées, processus arrêté ou session échouée : débit ramené à zéro.
- `miner stop` termine les groupes de processus des workers.

Les données locales sont dans `/hive/miners/custom/shbc-gpu/run/`.
Le package n'ouvre aucun serveur HTTP ni port de supervision.

Options supplémentaires acceptées : `--report-every 15`, `--startup-timeout 180`,
`--stall-timeout 180`, `--cpu-pause-ms 0..20`, `--mode public|solo`, `--device cuda`.
La configuration refuse les commandes shell et les arguments remplaçant le wallet.

## Compatibilité et limites vérifiées

Linux x86_64 avec **GLIBC 2.27 minimum**, Bash, `flock`, Python système 3.6+ pour
l'installation et la collecte des statistiques, pilote NVIDIA et `nvidia-smi`.
Le calcul utilise ensuite le Python 3.11 privé et CUDA 12.8. La ligne CUDA affichée
par `nvidia-smi` est la capacité du pilote, pas la preuve qu'un toolkit est installé.

La cible de cette release est le rig communiqué avec le pilote **595.91.07**, une
RTX 5060 Ti, deux RTX 3080, une RTX 3070 Ti et deux RTX 2080 Ti. Les anciens rigs
restés en pilote 550.142 ne font pas partie de cette validation CUDA 12.8.

Contrôles effectués hors GPU : installation et import des dépendances, vecteur CPU
officiel, compilation NVRTC des kernels en PTX et CUBIN pour SM 75/86/89/120,
configuration, statistiques, arrêt réel de processus simulés et intégrité de l'archive.
Le benchmark sélectionne aussi la puissance de la bonne carte par UUID ou bus PCI,
même quand chaque worker utilise le GPU CUDA logique 0.

Le correctif d'attente est testé hors GPU avec une copie différée : ordre du stream,
lecture après synchronisation, réutilisation du buffer, nonces et interruption du
démarrage. Le build vérifie aussi que le patch reproduit exactement le moteur livré.
**Ni les performances sur ces cartes, ni une connexion de minage, ni les premières
shares, ni la baisse du LA n'ont été validées ici sur un rig physique.** La release
reste expérimentale.

## Reconstruction

Le moteur vient de la révision officielle
`8ba9ff2b69123431e997e1b1d61c3c908ba2fee8`. Les licences et empreintes sont incluses
dans `hiveos/miner/`, avec le source `gpu_miner.upstream.py` et le patch
`gpu_miner.hive.patch`. Les versions, URL et empreintes des dépendances sont dans
`hiveos/dependencies.json` et `hiveos/requirements.lock`.

Depuis la racine du dépôt :

```bash
python3 -B -m unittest discover -s SHBC/tests -v
python3 -B SHBC/hiveos/bootstrap.py ensure
# Utiliser le chemin Python privé affiché par la commande précédente :
# CHEMIN_PYTHON_PRIVE -B -m unittest discover -s SHBC/tests -p "test_cuda_*.py" -v
# CHEMIN_PYTHON_PRIVE -B SHBC/tests/check_cuda_compile.py
bash SHBC/build.sh
```

Les kernels se compilent à l'exécution via NVRTC sur chaque architecture. Le build
assemble une intégration HiveOS ; aucun Toolkit CUDA système ni compilateur NVCC
n'est requis sur le rig. `SHA256SUMS` vérifie les assets publiés et
`PACKAGE_SHA256SUMS` vérifie les fichiers contenus dans l'archive.
