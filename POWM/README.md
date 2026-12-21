# POWM pour HiveOS · 1.0.2_hive.3

Intégration expérimentale du [mineur officiel PowMachina v1.0.2](https://github.com/powmachina/powmachina/releases/tag/v1.0.2). Linux x86-64, Python 3.6+, Bash, flock, nvidia-smi, NVIDIA 580 ou plus récent. La branche 550.142 est trop ancienne. Le client utilise la voie GPU MachinaHash-G. Le module CUDA expérimental est compilé séparément. Aucun frais ajouté par cette intégration. Le protocole réserve 5 % de la subvention jusqu’au bloc 2 100 000. Le démarrage de l’émission s’étale sur 20 000 blocs.

## Installation

1. Crée un wallet sur un PC de confiance avec les [outils officiels](https://powmachina.com/download/). Garde la phrase de récupération, le mot de passe et les fichiers privés hors du rig. Dans HiveOS, ajoute le coin POWM si nécessaire et uniquement ton adresse publique de réception.
2. Télécharge la [Flight Sheet mainnet](https://github.com/Driccine/hiveos-custom-miners/releases/download/powm-v1.0.2-hive.3/Flight-Sheet-POWM-Mainnet.json). Importe une fiche dans Flight Sheets puis sélectionne le bon wallet. Vérifie le réseau avant de l’appliquer.
3. Commence sur un seul rig. Attends la connexion Stratum, le contrôle du DAG, puis les lignes de vitesse et les shares acceptées. Vérifie les crédits dans ton wallet synchronisé avant de déployer le reste du parc.

### Saisie manuelle

| Champ | Valeur |
|---|---|
| Miner | Custom |
| Miner name | `powm` |
| Installation URL | `https://github.com/Driccine/hiveos-custom-miners/releases/download/powm-v1.0.2-hive.3/powm-1.0.2_hive.3.tar.gz` |
| Hash algorithm | `MachinaHash-G` |
| Wallet and worker template | `%WAL%.%WORKER_NAME%` |
| Pass | `x` |

| Mode | Adresse publique | Pool URL | Extra config arguments |
|---|---|---|---|
| Mainnet, nœud démarré par la fiche | `powm1q…` | `stratum+tcp://127.0.0.1:7699` | `--local-node --low-la --batch-ms 120 --wait-us 2000` |
| Mainnet, serveur existant | `powm1q…` | URL Stratum POWM confirmée de ton serveur | `--low-la --batch-ms 120 --wait-us 2000` |

Le testnet est terminé. Le modèle public est autonome. Avec un serveur distant, remplacer les deux URL de la fiche par celle du serveur, retirer `--local-node` et conserver `--low-la --batch-ms 120 --wait-us 2000`. L’adresse de paiement doit être celle d’un wallet mainnet. Les noms DNS des seeds servent au trafic P2P uniquement. Ne publier aucune adresse personnelle ou IP privée.

## Profil Low LA

Pour éviter la charge de validation des blocs sur le rig, privilégier un seul nœud complet sur une autre machine. Le serveur Stratum du nœud peut écouter sur son adresse IP privée, port TCP 7699. Conserver le RPC sur la boucle locale. Ne pas exposer Stratum à Internet. Le réseau doit être de confiance. Vérifier la route depuis le rig avant de basculer une fiche.

Le lanceur découvre une seule fois les périphériques via l’API du pilote CUDA et associe chaque ordinal à son UUID et à son bus PCI NVIDIA. Il conserve les masques CUDA hérités, y compris les UUID. Sans masque ni ordre hérité, il utilise l’ordre PCI. L’option `--gpu-devices` désigne les **ordinaux visibles CUDA** du journal. Les capteurs NVML sont consultés par UUID, sans relancer nvidia-smi à chaque collecte. Les sondes absentes ne sont pas inventées.

### Durée des calculs CUDA

Le client officiel termine le calcul CUDA en cours avant de changer de travail. Avec `--low-la --batch-ms 120 --wait-us 2000`, le réglage automatique vise 120 ms au lieu de 250 ms. Le contrôle final tente de ramener les lots trop longs sous 180 ms. La durée effective dépend de la carte, de sa fréquence et de la taille minimale de grille. Un changement plus rapide peut coûter du débit brut. Aucun gain de production n’est garanti.

- `--low-la` seul conserve la cible de 250 ms et les pauses progressives. Le lanceur borne GOMAXPROCS à deux pour le processus sans toucher à l’affinité CPU, au pilote ou aux fréquences.
- `--batch-ms` accepte 80 à 250 avec `--low-la`. Chaque carte mémorise une estimation du temps de calcul. Après une première vérification, le processus dort jusqu’à 80 % de cette estimation avant de contrôler la fin du calcul. Les mesures plus courtes sont prises en compte immédiatement et les hausses sont limitées à 5 % par lot. Le premier lot et chaque nouvelle époque démarrent sans estimation.
- `--wait-us` règle la pause maximale **entre les sondages de fin** (500 à 4 000 µs). La phase de sommeil initiale en mode adaptatif peut durer plus longtemps. Le flux CUDA est toujours vérifié avant de récupérer le résultat.
- Pour revenir au profil classique, retirer `--batch-ms 120`. Pour retrouver le module CUDA officiel, retirer les trois options Low LA, batch et wait. Les kernels, les contrôles d’époque et les règles de soumission sont ceux de la source v1.0.2.

### Choisir le mode de minage

En mode local, le programme lance le nœud officiel powmachinad sur le rig, synchronise la chaîne en sortie puis utilise la Sharepool intégrée au protocole. Il ouvre uniquement Stratum sur 127.0.0.1:7699, sans RPC ni port ouvert au LAN. La Sharepool crédite les shares incluses pour l’adresse de connexion. Un bloc trouvé localement peut quitter la chaîne active. La chaîne persiste dans `~/.local/share/powm-hiveos/chain/mainnet` sous le compte qui lance le mineur. Prévoir de la place disque et de la RAM pour le DAG complet. Vérifier la mémoire disponible, idéalement au moins 6 Gio libres, et surveiller la charge CPU de validation sur les petits rigs. Le nœud a besoin de DNS et d’accès P2P sortant, en particulier le port 7696. Si les seeds ne répondent pas, la synchronisation reste incertaine. Ne pas lancer deux nœuds sur le même port.

Pour économiser cette charge une fois un serveur disponible, renseigne son URL Stratum et retire `--local-node`. Vérifie que le serveur accepte le protocole POWM et paie ton adresse. Les connexions TCP sont en clair. Utilise `stratum+ssl://` si le serveur le prend en charge. La reconnexion au même serveur est gérée par le client officiel. Aucun portefeuille privé sur HiveOS. Le mineur peut créer sa propre clé de finalité distincte du wallet dans son dossier de configuration utilisateur.

Le mode GPU seul est forcé avec `--cpu=false --gpu=on`. Par défaut toutes les cartes visibles sont demandées. Ajoute par exemple `--gpu-devices 0,2 --gpu-duty 85` pour cibler deux cartes à 85 % du temps GPU. Le nom du worker fait 1 à 32 caractères parmi lettres ASCII, chiffres, tiret et souligné. Toute option de remplacement du wallet, du serveur, de la bibliothèque ou du mode CPU est refusée.

## Diagnostic

Après installation sur le rig, ouvre le shell HiveOS.

```bash
cd /hive/miners/custom/powm
./h-check.sh
tail -n 40 /var/log/miner/powm/powm.log
./h-la.sh 60
```

Pour un benchmark local sans pool ni adresse, arrête d’abord le minage sur les cartes concernées, puis lance `./h-check.sh --benchmark 0` pour GPU 0 ou `./h-check.sh --benchmark all`. Comparer ensuite avec `./h-check.sh --benchmark-la all`. Le test dure 60 secondes après initialisation et signale tout GPU demandé sans débit positif.

Le rapport du mineur arrive toutes les 30 s. HiveOS reçoit la somme en kH/s, les valeurs par carte en H/s et les compteurs accepted/rejected. Le bus PCI provient de la table de démarrage et les capteurs de NVML. Au-delà de 75 s sans rapport, les statistiques expirent. Une pause de la voie G peut être normale avec l’alternance CPU/GPU du réseau.

Sur les images dotées de glibc antérieure à 2.34, trois paquets officiels Debian 12 amd64 sont téléchargés au premier démarrage puis vérifiés par SHA-256 et extraits par dpkg-deb dans `~/.cache/powmachina-hiveos`. Aucun paquet système n’est installé. Accès HTTPS à deb.debian.org ou snapshot.debian.org requis dans ce cas. Le chargeur privé n’actualise pas le pilote NVIDIA.

Après stabilisation du DAG, relever sur un seul rig la charge à 1, 5 et 15 min, les threads R et D, le CPU du mineur, les kH/s et les shares avec `./h-la.sh 300`. Refaire la mesure après un changement de profil en laissant les anciennes moyennes décroître. La charge est globale pour Linux, les états R et D sont échantillonnés pour le mineur. Comparer les compteurs acceptés et rejetés sur des durées égales. Aucun seuil de LA garanti.

### Comparer sur une seule machine

Sur un rig **dont le mineur est arrêté**, depuis `/hive/miners/custom/powm`, exécuter `./h-check.sh --compare all` ou remplacer `all` par `0` pour la première carte. L’ordre A, B, B, A compare deux essais par profil sur le même module. A correspond à Low LA classique à 250 ms et B au profil adaptatif à 120 ms. Chaque mesure dure 60 s après initialisation. Ce test local exige le même pilote et des réglages de puissance constants. Il ne soumet aucune share. Il ne démarre et n’arrête aucun autre programme de minage. Pour le détail du réglage CUDA, lancer `POWM_GPU_TUNE_LOG=1 ./h-check.sh --compare all`.

Pour tester en conditions réelles, conserver le serveur et les fréquences, et relancer **seulement le mineur du rig d’essai** à chaque changement de profil. Relever après initialisation les MH/s, la charge Linux et les refus sur des durées égales. Comparer plusieurs fenêtres. La difficulté des shares varie et les seuls nombres de shares ou de blocs ne mesurent pas le débit. Les crédits d’une adresse partagée cumulent tous ses rigs.

### Sur le nœud Linux distinct

Les deux outils joints à la préversion se lancent avec Python 3.8 ou plus récent, sous le compte qui exécute le nœud. Ils lisent le RPC sur 127.0.0.1:7697 et ne modifient aucun service. Vérifier leurs empreintes dans SHA256SUMS.

```bash
python3 check-node.py
python3 powm-watch.py --log ~/.powmachina/node.log --interval 5
```

Le premier compare le processus au binaire sur disque et contrôle les ports et la synchro. Le second fait défiler les débits estimés par connexion et les compteurs Stratum. Filtrer avec `--rig NOM_DU_WORKER --duration 1800`, ou ajouter `--jsonl` pour une sortie structurée. Les lignes du journal sont comptées à partir du démarrage du suivi. Le relevé par connexion repart de zéro après une reconnexion. L’option `--address ADRESSE_PUBLIQUE` ajoute le crédit de l’ensemble de cette adresse. Aucune clé ni phrase de récupération requise.

## Provenance et validation

[Sources exactes](https://github.com/powmachina/powmachina/tree/d228f6a4ebfa627034d954511005ef01adfc823a) et [guide de minage](https://powmachina.com/docs/mining/). Les trois binaires v1.0.2 sont vérifiés contre le manifeste officiel signé avec Minisign. Les sources amont sont fournies séparément dans la préversion. Le module optionnel libpowm-la.so est construit avec nvcc 12.9.1 et le correctif de synchronisation hôte dans cuda/. Il dispose de sa propre empreinte low-la.sha256 et ne porte pas la signature amont. Les versions et empreintes des outils sont dans cuda/redistrib.lock. Le SDK est extrait localement sans installation système. Les notices et les empreintes des fichiers amont figurent dans vendor. La signature amont porte sur ces fichiers et non sur l’intégration HiveOS. L’archive compilée demande GLIBC 2.34, GLIBCXX 3.4.21 et CXXABI 1.3.9. Le module CUDA couvre sm_75, 80, 86, 89, 90 et 120 avec PTX 120. Aucun toolkit CUDA à installer sur les RTX.

Depuis ce dossier, sous Linux x86-64 récent avec Python 3, cryptography, bash, curl, binutils, git, GCC/G++ 13 ou 14, dpkg-deb, patch, xz et les utilitaires GNU, exécuter dans l’ordre les commandes suivantes.

```bash
bash build.sh
python3 -B -m unittest discover -s tests -v
bash package.sh
(cd dist && sha256sum -c SHA256SUMS)
```

Les tests couvrent la configuration, les deux réseaux, la sélection GPU, la supervision, les relevés HiveOS, l’ABI des deux plugins, les masques multi-GPU, la propagation des erreurs de synchronisation et les pauses hôte, un client officiel avec périphériques simulés et un vrai serveur Stratum en regtest isolé. Le plugin factice n’entre pas dans le paquet. Les essais locaux ne valident ni calcul CUDA sur un GPU physique, ni connexion publique, ni acceptation de shares, ni gains.
