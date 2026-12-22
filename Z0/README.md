# Z0 · QPoW pour HiveOS NVIDIA

Dernière version référencée par le dépôt : **1.0.0_hive.3** pour Linux x86-64. La branche de test prépare **1.0.0_hive.4** (non publiée). [Télécharger la Flight Sheet](https://github.com/Driccine/hiveos-custom-miners/releases/download/z0-v1.0.0-hive.3/Flight-Sheet-Z0.json) · [Archive et empreintes](https://github.com/Driccine/hiveos-custom-miners/releases/tag/z0-v1.0.0-hive.3)

## Installation sur un rig

1. Sur [Start mining](https://pool.z0.network/start), colle l’adresse publique complète de réception Z0 mainnet de ton wallet. Dans **Recevoir**, ouvre **Avancé** si le wallet présente une adresse courte. Utilise l’adresse complète, pas la clé au format hexadécimal. Clique sur **Get worker ID** une seule fois. Si tu as déjà un identifiant enregistré, réutilise-le. Ne communique jamais ta phrase de récupération.
2. Sur [My miner](https://pool.z0.network/miner), vérifie que cet identifiant correspond à ton adresse de paiement. Le contrôle automatique vérifie seulement que l’identifiant existe.
3. Dans HiveOS, crée un wallet de coin personnalisé **Z0**. Mets comme adresse le **Worker ID** de 15 caractères commençant par `z0w`, sans point ni nom de rig. Utilise le même identifiant sur les rigs destinés à cette adresse.
4. Importe le fichier JSON, sélectionne ce wallet dans la Flight Sheet et applique-la d’abord à un seul rig. Attends que le compteur **ok** augmente puis vérifie que le bon rig et ses shares apparaissent sur la pool.

### Saisie manuelle

| Champ | Valeur |
| --- | --- |
| Coin | `Z0` |
| Pool | Configure in miner |
| Miner | Custom |
| Miner name | `z0-miner` |
| Installation URL | `https://github.com/Driccine/hiveos-custom-miners/releases/download/z0-v1.0.0-hive.3/z0-miner-1.0.0_hive.3.tar.gz` |
| Hash algorithm | `qpow` |
| Wallet and worker template | `%WAL%` |
| Pool URL | `https://pool.z0.network` |
| Pass | `x` |
| Extra config arguments | `--engine cuda` |

Le nom du rig accepte 1 à 32 lettres ASCII, chiffres, tirets ou traits de soulignement. Avec le modèle simple `%WAL%`, le script prend WORKER_NAME, RIG_NAME ou le nom Linux. L’identifiant enregistré donne l’argument `--account <worker-id>.<rig>`. La pool peut accepter des shares d’un identifiant inconnu sans les créditer. Le démarrage s’arrête si l’API ne confirme pas le Worker ID.

L’adresse complète mainnet `z01…` de 2 873 caractères reste acceptée sous réserve du contrôle Bech32m, si HiveOS la transmet en entier. Dans ce cas, le mineur demande une inscription à chaque démarrage. Privilégie le Worker ID pour conserver le même suivi. L’adresse courte de 62 ou 69 caractères ne remplace ni l’adresse complète ni le Worker ID.

## Réseau et GPU

- Le mineur demande au site officiel le serveur, le port, l’empreinte du certificat et le jeton QPoW. HTTPS sortant sur 443 puis QUIC/UDP vers le serveur annoncé. Le 12 décembre 2026 la pool indiquait `mine.z0.network:7777`. Laisse le champ Pool URL en HTTPS.
- Profil CUDA pour les rigs où la commande `z0-miner devices` liste les cartes sous CUDA. Il faut Python 3.8+, curl, les certificats HTTPS et une GLIBC compatible avec la cible 2.31. Cette version utilise curl pour les contrôles de la pool et conserve la validation TLS. Le mode Worker ID transmet directement la destination et l’empreinte au mineur. Le jeton reste en mémoire.
- Les cartes NVIDIA dédiées sont sélectionnées par défaut. Pour en limiter le nombre, utilise par exemple `--engine cuda --devices 0,1` après lecture de la liste des périphériques. Les index wgpu peuvent différer de nvidia-smi.
- CUDA demande un pilote 580 ou plus récent avec la bibliothèque NVRTC selon les [prérequis amont](https://github.com/z0-Network/z0-Miner/tree/v1.0.0). Sur un autre rig sans CUDA compatible, utilise `--engine wgpu` uniquement si la liste des périphériques indique des cartes NVIDIA Vulkan. Le lanceur HiveOS ne bascule jamais sur le CPU. Il ne modifie ni pilotes, ni fréquences, ni puissance.
- Les débits mesurés sont transmis toutes les 10 s dans l’ordre des cartes initialisées par le moteur. Le total est la somme des compteurs. Aucun rattachement PCI n’est déduit. Les shares acceptées et refusées sont comptées pour le rig. Une mesure vieille de plus de 45 s est écartée.

## Diagnostic

Après installation, la première commande contrôle la configuration, le Worker ID et la découverte HTTPS sans démarrer le minage. Elle interroge les moteurs GPU si le mineur est arrêté. La seconde affiche les événements récents en masquant les identifiants. Évite de partager des journaux contenant ton adresse ou ton identifiant.

```bash
bash /hive/miners/custom/z0-miner/h-check.sh
tail -n 25 /var/log/miner/custom/z0-miner.log 2>&1 | sed -E 's/z0(1|w)[a-zA-Z0-9]+/[masqué]/g'
```

Si `args.json` manque, lis le journal avant de relancer. La version hive.3 y enregistre les erreurs de configuration. Un refus HTTP sur le contrôle du worker et un refus sur la découverte de la pool sont indiqués séparément. Si le débit reste à zéro, vérifie que le moteur voit des cartes NVIDIA et que le trafic UDP sortant vers la destination publiée est autorisé. Si `ok` reste à zéro, contrôle la connexion et les éventuels rejets. Le débit local seul ne confirme aucun crédit.

## Construction et validation

[Source officielle Apache-2.0](https://github.com/z0-Network/z0-Miner/tree/f8e739e25091576f234e69983d4efab10f2171db) recompilée avec `per-gpu.patch`. Le correctif relève les compteurs par GPU, filtre les périphériques Vulkan et ajoute les mesures au journal. Il conserve les kernels, la recherche de nonces et le protocole de soumission. Aucun frais ajouté par cette intégration. La [pool](https://pool.z0.network/start) publie ses frais et ses règles PPLNS. Les paiements sont en Z0.

```bash
bash Z0/build.sh build-z0
bash Z0/package.sh build-z0 dist-z0
```

Le fichier BUILD.txt indique les dépendances et l’empreinte du binaire. La publication inclut le code source amont modifié, les notices et SHA256SUMS. Les scripts HiveOS sont dans ce dossier au même tag. Pour vérifier tous les fichiers téléchargés ensemble, exécute `sha256sum -c SHA256SUMS`.

Les tests couvrent les échanges avec une pool locale simulée, les changements de jobs, la reconnexion, les compteurs, le refus des configurations incorrectes, l’arrêt et la structure de l’archive. La machine de compilation n’a pas de GPU NVIDIA. Le démarrage réel sous HiveOS, le classement physique des cartes, la connexion QUIC au mainnet et les shares créditées restent à confirmer sur le rig.

## Candidat hive.4 — Low LA et MinerOS (avant publication)

La Flight Sheet de cette branche cible un **asset futur** : ne pas l’appliquer
avant que le package soit construit et vérifié. Pour un essai sur hive.3 déjà
installé, conserver son URL et utiliser les arguments
`--engine cuda --gpu-throttle-ms 2` (sans changer de pilote).

- Sur un rig de 2 à 4 CPU logiques disponibles, le lanceur limite le runtime
  réseau Tokio à un thread. Chaque GPU conserve son worker dédié. Le moteur
  CUDA amont utilise déjà la synchronisation bloquante.
- Le profil propose une pause de 2 ms entre les lancements GPU. La valeur peut
  être modifiée à 0, 5 ou 10 ms pour un essai comparatif ; une pause trop longue
  réduit le hashrate. Aucun objectif de LA n’est garanti.
- Aucun changement des kernels, des pilotes, des fréquences ou de la puissance.
- Le profil CUDA ne bascule pas au CPU. Driver NVIDIA >= 580, NVRTC 12.x/13.x
  accessible à l’éditeur de liens, Python >= 3.8 et GLIBC >= 2.31 pour notre
  binaire recompilé (à vérifier dans BUILD.txt). Ubuntu 20.04/22.04/24.04 x86-64
  selon les prérequis MinerOS et le pilote effectivement installé.
- HTTPS/TLS 443 pour la découverte puis QUIC/UDP sur le port annoncé (pas de
  Stratum). Ne pas figer 7777 ni 9933. Vérifier la connexion et les shares
  sur le rig avant de généraliser.

### Fiche MinerOS (saisie manuelle)

Après validation de l’archive hive.4, dans MinerOS, choisir cette archive Linux,
le mineur z0-miner, la version 1.0.0_hive.4 et le chemin relatif
`z0-miner/mineros-run.py`. Enregistrer le Worker ID public z0w… comme wallet
et `https://pool.z0.network` comme pool. Arguments (un par ligne) :

```text
--wallet
{wallet}
--rig
{rig}
--pool-site
{pool}
--gpu-throttle-ms
2
```

L'adaptateur sélectionne explicitement les UUID NVIDIA dans CUDA_VISIBLE_DEVICES.
Il publie dans MINEROS_STATS le débit total, les shares du rig et les débits
par UUID si le nombre de compteurs concorde. Aucune répartition artificielle
des shares par carte. Une liste d'UUID explicite peut être fournie via
`--gpu-uuids` (UUID complets séparés par des virgules), jamais avec des indices
supposés équivalents. Le chemin de statistiques est fourni par l'agent MinerOS.
Ce profil ne modifie pas le dashboard Windows ni son agent.

### Test A/B sur RingGPU01 (2 CPU, 5 RTX 2080 Ti)

Avant de commencer, noter le pilote et le LA au repos. Faire les tests sur un seul
rig, sans autre mineur simultané. Pour chaque valeur 0, 2, 5 et éventuellement
10 ms, attendre 15 minutes après démarrage et relever à intervalles réguliers :

```bash
uptime
vmstat 1 5
ps -eLo pid,tid,stat,pcpu,wchan:25,comm --sort=-pcpu | head -25
nvidia-smi --query-gpu=index,uuid,utilization.gpu,power.draw,temperature.gpu --format=csv
```

Comparer LA1/LA5/LA15, utilisation CPU, débit par GPU, shares acceptées/rejetées
et puissance. Cible LA5 <= 3 avec une perte de débit <= 5 % par rapport à la
configuration de référence, sans GPU absent ni hausse anormale des rejets.
Le LA Linux inclut les tâches en attente non interruptible ; un throttle seul
ne corrige pas toutes les causes de LA élevé. Si aucune mesure ne satisfait
les critères, ne pas promouvoir le candidat stable.

État de validation : tests Python et syntaxe Bash hors ligne réussis ;
compilation du candidat, archive réelle, lancement CUDA, assertions de
correspondance physique, connexion QUIC publique et shares non vérifiés.
