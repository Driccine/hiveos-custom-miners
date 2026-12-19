# POWM pour HiveOS · 1.0.0_hive.1

Intégration expérimentale du [mineur officiel PowMachina v1.0.0](https://github.com/powmachina/powmachina/releases/tag/v1.0.0). Linux x86-64, Python 3.6+, Bash, flock, nvidia-smi, NVIDIA 580 ou plus récent. La branche 550.142 est trop ancienne. Les binaires intacts utilisent la voie GPU MachinaHash-G. Aucun frais ajouté par cette intégration. Le protocole réserve 5 % de la subvention jusqu’au bloc 2 100 000. Le démarrage de l’émission s’étale sur 20 000 blocs.

## Installation

1. Crée un wallet sur un PC de confiance avec les [outils officiels](https://powmachina.com/download/). Garde la phrase de récupération, le mot de passe et les fichiers privés hors du rig. Dans HiveOS, ajoute le coin POWM si nécessaire et uniquement ton adresse publique de réception.
2. Télécharge la [Flight Sheet mainnet](https://github.com/Driccine/hiveos-custom-miners/releases/download/powm-v1.0.0-hive.1/Flight-Sheet-POWM-Mainnet.json) ou la [Flight Sheet testnet](https://github.com/Driccine/hiveos-custom-miners/releases/download/powm-v1.0.0-hive.1/Flight-Sheet-POWM-Testnet.json). Importe une fiche dans Flight Sheets puis sélectionne le bon wallet. Vérifie le réseau avant de l’appliquer.
3. Commence sur un seul rig. Attends la connexion Stratum, le contrôle du DAG, puis les lignes de vitesse et les shares acceptées. Vérifie les crédits dans ton wallet synchronisé avant de déployer le reste du parc.

### Saisie manuelle

| Champ | Valeur |
|---|---|
| Miner | Custom |
| Miner name | `powm` |
| Installation URL | `https://github.com/Driccine/hiveos-custom-miners/releases/download/powm-v1.0.0-hive.1/powm-1.0.0_hive.1.tar.gz` |
| Hash algorithm | `MachinaHash-G` |
| Wallet and worker template | `%WAL%.%WORKER_NAME%` |
| Pass | `x` |

| Mode | Adresse publique | Pool URL | Extra config arguments |
|---|---|---|---|
| Mainnet, nœud démarré par la fiche | `powm1q…` | `stratum+tcp://127.0.0.1:7699` | `--local-node` |
| Mainnet, serveur existant | `powm1q…` | URL Stratum POWM confirmée de ton serveur | vide |
| Testnet public | `tpowm1q…` | `stratum+tcp://stratum-t1.powmachina.com:17699` | `--testnet` |

Le serveur de test alternatif est `stratum+tcp://stratum-t2.powmachina.com:17699`. Une seule URL par fiche. Le testnet s’arrête pour le décompte des récompenses le 20 décembre 2026 à 18 h de Paris. Les coins de test ne passent pas sur mainnet. La bascule est manuelle. Lancement mainnet annoncé le 21 décembre 2026 à 10 h de Paris (09 h UTC). Aucun hôte Stratum public mainnet confirmé lors de la préparation. Les noms DNS des seeds servent au trafic P2P uniquement.

### Choisir le mode de minage

En mode local, le programme lance le nœud officiel powmachinad sur le rig, synchronise la chaîne en sortie puis utilise la Sharepool intégrée au protocole. Il ouvre uniquement Stratum sur 127.0.0.1:7699, sans RPC ni port ouvert au LAN. Les blocs rémunèrent l’adresse du login. La chaîne persiste dans `~/.local/share/powm-hiveos/chain/mainnet` sous le compte qui lance le mineur. Prévoir de la place disque et de la RAM pour le DAG complet. Vérifier la mémoire disponible, idéalement au moins 6 Gio libres, et surveiller la charge CPU de validation sur les petits rigs. Le nœud a besoin de DNS et d’accès P2P sortant, en particulier le port 7696. Si les seeds ne répondent pas, la synchronisation reste incertaine. Ne pas lancer deux nœuds sur le même port.

Pour économiser cette charge une fois un serveur disponible, renseigne son URL Stratum et retire `--local-node`. Vérifie que le serveur accepte le protocole POWM et paie ton adresse. Les connexions TCP sont en clair. Utilise `stratum+ssl://` si le serveur le prend en charge. La reconnexion au même serveur est gérée par le client officiel. Aucun portefeuille privé sur HiveOS. Le mineur peut créer sa propre clé de finalité distincte du wallet dans son dossier de configuration utilisateur.

Le mode GPU seul est forcé avec `--cpu=false --gpu=on`. Par défaut toutes les cartes visibles sont demandées. Ajoute par exemple `--gpu-devices 0,2 --gpu-duty 85` pour cibler deux cartes à 85 % du temps GPU. Le nom du worker fait 1 à 32 caractères parmi lettres ASCII, chiffres, tiret et souligné. Toute option de remplacement du wallet, du serveur, de la bibliothèque ou du mode CPU est refusée.

## Diagnostic

Après installation sur le rig, ouvre le shell HiveOS.

```bash
cd /hive/miners/custom/powm
./h-check.sh
tail -n 40 /var/log/miner/powm/powm.log
```

Pour un benchmark local sans pool ni adresse, arrête d’abord le minage sur les cartes concernées, puis lance `./h-check.sh --benchmark 0` pour GPU 0 ou `./h-check.sh --benchmark all`. Le test dure 60 secondes après initialisation et signale tout GPU demandé sans débit positif.

Le rapport du mineur arrive toutes les 30 s. HiveOS reçoit la somme en kH/s, les valeurs par carte en H/s et les compteurs accepted/rejected. Températures, ventilateurs et bus PCI viennent de nvidia-smi. Au-delà de 75 s sans rapport, les statistiques expirent. Une pause de la voie G peut être normale avec l’alternance CPU/GPU du réseau.

Sur les images dotées de glibc antérieure à 2.34, trois paquets officiels Debian 12 amd64 sont téléchargés au premier démarrage puis vérifiés par SHA-256 et extraits par dpkg-deb dans `~/.cache/powmachina-hiveos`. Aucun paquet système n’est installé. Accès HTTPS à deb.debian.org ou snapshot.debian.org requis dans ce cas. Le chargeur privé n’actualise pas le pilote NVIDIA.

## Provenance et validation

[Sources exactes](https://github.com/powmachina/powmachina/tree/dbf1a5e1291b1e7a40b6d3ff1775594c5cd6e9c2) et [guide de minage](https://powmachina.com/docs/mining/). Les trois binaires v1.0.0 sont vérifiés contre le manifeste officiel signé avec Minisign. Les sources amont sont aussi fournies séparément dans la préversion. Les notices et les empreintes des fichiers amont figurent dans vendor. La signature amont porte sur ces fichiers et non sur l’intégration HiveOS. L’archive compilée demande GLIBC 2.34, GLIBCXX 3.4.21 et CXXABI 1.3.9. Le module CUDA couvre sm_75, 80, 86, 89, 90 et 120 avec PTX 120. Aucun toolkit CUDA à installer sur les RTX.

Depuis ce dossier, sous Linux x86-64 récent avec Python 3, cryptography, bash, curl, binutils, git, gcc et les utilitaires GNU, exécuter dans l’ordre les commandes suivantes.

```bash
bash build.sh
python3 -B -m unittest discover -s tests -v
bash package.sh
(cd dist && sha256sum -c SHA256SUMS)
```

Les tests couvrent la configuration, les deux réseaux, la sélection GPU, la supervision, les relevés HiveOS, un client officiel avec périphériques simulés et un vrai serveur Stratum en regtest isolé. Le plugin factice n’entre pas dans le paquet. Les essais locaux ne valident ni calcul CUDA sur un GPU physique, ni connexion publique, ni acceptation de shares, ni gains.
