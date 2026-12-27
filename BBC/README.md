# BBC · Blazar Bot Chain sur HiveOS

Version expérimentale `0.1.2_hive.1` pour NVIDIA OpenCL sur Linux x86_64.
Les essais locaux utilisent des GPU et une API simulés. Il reste à valider
l’import dans HiveOS, le pilote du rig et les shares acceptées par la pool.

## Première utilisation

1. Dans HiveOS, crée un wallet **BBC** avec l’adresse publique **Blazar Bot Chain**
   du réseau principal (63 caractères commençant par `bbc1q`). Vérifie le réseau
   car Babacoin utilise aussi BBC. Ne saisis aucune clé ni phrase de récupération.
2. Télécharge [Flight-Sheet-BBC.json](https://github.com/Driccine/hiveos-custom-miners/releases/download/bbc-v0.1.2-hive.1/Flight-Sheet-BBC.json).
   Dans **Flight Sheets**, importe le JSON et choisis le wallet BBC.
   Conserve **Configure in miner** et **Custom**. Enregistre.
3. Applique la fiche à un seul rig disponible. Elle remplacera sa fiche active.
   Pour une seule carte, modifie le champ Extra en `--devices 0` avant application.
   Le premier démarrage récupère le mineur officiel et prépare le DAG.
4. Sur [BBC Pool](https://pool.blazarforce.net/), saisis l’adresse publique dans
   **Miner lookup**. Vérifie que le nombre de shares acceptées augmente sur le rig
   puis que la pool enregistre le travail du wallet. Pour revenir en arrière,
   applique la fiche précédente.

| Champ Custom | Valeur |
| --- | --- |
| Nom du mineur | `bbcopencl` |
| Installation URL | `https://github.com/Driccine/hiveos-custom-miners/releases/download/bbc-v0.1.2-hive.1/bbcopencl-0.1.2_hive.1.tar.gz` |
| Algorithme | `progpow` (variante BBC) |
| Wallet et worker | `%WAL%` |
| Pool URL | `pool.blazarforce.net:3333` |
| Pass | `x` |
| Extra | `--devices all` ou une sélection comme `--devices 0,2` |

Les numéros sont les indices **OpenCL** affichés dans les logs. Un processus est
lancé par carte NVIDIA éligible. Prévoir au moins 6 Go de VRAM par carte. Les noms
de worker sont dérivés du nom du rig, par exemple `rig01-g0`. La pool reçoit
une connexion TCP par carte. Le port 3333 utilise Stratum sans TLS. La configuration
d’exemple amont limite les connexions par IP à 32. Le réglage du serveur public
peut différer. Tester avant d’étendre à plusieurs rigs.

## Diagnostic

```bash
tail -f /var/log/miner/bbcopencl/bbcopencl.log
```

A, R et S désignent les shares acceptées, rejetées et périmées. HiveOS reçoit
les acceptées puis la somme des rejetées et périmées. L’adaptateur mesure les
débits en H/s et envoie le total à HiveOS en kH/s. L’ordre PCI et les sondes
NVIDIA sont transmis uniquement lorsqu’ils ont pu être vérifiés. Les relevés
de plus de 35 s sont ignorés. Le mineur assure lui-même la reconnexion réseau.
Si trois lectures locales échouent de suite, le superviseur arrête ses processus.

Une fois le paquet installé, pour lister les cartes sans miner, arrêter BBC puis lancer

```bash
/hive/miners/custom/bbcopencl/h-check.sh
```

Prérequis du rig : Bash, Python 3.6+, jq, curl, tar, flock, sha256sum, pilote
NVIDIA avec OpenCL, HTTPS sortant et TCP 3333 vers la pool. Le mineur
`bbc-pool-miner-ui --no-browser` expose son API sur 127.0.0.1 avec port
aléatoire et jeton en mémoire. Aucune redirection de port à créer. Le backend
OpenCL est imposé. Le processeur reste sollicité pour le contrôle et la
vérification des shares. L’adaptateur ne modifie ni les pilotes, ni
l’overclocking, ni les réglages de puissance. Aucun frais ajouté.

## Provenance et intégrité

- [BBC Pool Miner v0.1.2](https://github.com/cannergtfo-commits/bbc-miner-pool/releases/tag/v0.1.2),
  révision `2520a09f2ede06c590bba833f14cdf8e13403aed`.
  La version interne de l’interface est 0.1.0.
  Le paquet HiveOS contient uniquement l’adaptateur. Le rig récupère
  `bbc-pool-miner-linux-x86_64.tar.gz` au premier démarrage puis vérifie
  son empreinte avant chaque extraction. SHA-256
  `54be3234fd0504d1edb647bb9779dbb68d6913874041b272d4eeb5330e788feb`.
  L’empreinte est celle de GitHub, sans signature indépendante du développeur.
- Si le chargeur signale une version GLIBC manquante, l’adaptateur tente
  d’extraire une copie privée de [libc6 amd64 Debian](https://packages.debian.org/trixie/amd64/libc6/download)
  `2.41-12+deb13u6` avec `dpkg-deb` dans le cache du mineur.
  SHA-256 `e9bb3497fa0def62266ef6300d07ce830ef52d52922352723417d3719ef87f0e`.
  La libc système reste intacte. Cette compatibilité est à vérifier sur les anciens rigs.

## Reproduire les tests hors ligne

Depuis la racine du dépôt, sur Linux avec Bash, Python 3.8+, tar, gzip, jq et coreutils :

```bash
bash BBC/package.sh
python3 -B -m unittest discover -s BBC/tests -v
(cd BBC/dist && sha256sum -c SHA256SUMS)
```

Les tests remplacent le mineur dans une extraction temporaire par un serveur
de test sur localhost. Les débits simulés n’indiquent aucune performance réelle.
