# BBC LAN · Blazar Bot Chain sur HiveOS

L’adaptateur `bbclan` 0.1.2_hive.2 pilote le mineur officiel v0.1.2 via son API locale.
Il cible un **serveur Stratum BBC privé** sur le réseau du rig, en TCP sans TLS sur le port 3333.
Il ne démarre ni le nœud ni le serveur et ne bascule jamais automatiquement sur la pool publique.
La version [bbcopencl pour la pool publique](https://github.com/Driccine/hiveos-custom-miners/releases/tag/bbc-v0.1.2-hive.1) reste disponible séparément.

## Préparer puis appliquer la fiche

1. Vérifier que le nœud est synchronisé et que le serveur Stratum BBC reçoit du travail.
   Restreindre le port 3333 aux rigs sur un réseau de confiance et conserver le RPC du nœud en local.
2. Télécharger [le modèle JSON](https://github.com/Driccine/hiveos-custom-miners/releases/download/bbc-v0.1.2-hive.2/Flight-Sheet-BBC.json).
   Remplacer **les deux occurrences** de `192.0.2.1` par l’IPv4 privée du serveur,
   garder `:3333`. L’adaptateur refuse l’adresse d’exemple et les adresses publiques.
3. Dans HiveOS, importer la fiche et sélectionner son wallet **Blazar Bot Chain** mainnet
   (adresse publique `bbc1q…`). Vérifier que le serveur est configuré pour le destinataire prévu.
   Conserver `%WAL%` seul. Ne jamais saisir de clé privée ni de phrase de récupération.
4. Appliquer à un seul rig. Contrôler la destination et le compteur A sur chaque GPU,
   puis vérifier les shares côté serveur avant de passer à d’autres rigs.
   Pour revenir sur la pool publique, réappliquer l’ancienne fiche.

| Champ HiveOS | Valeur |
| --- | --- |
| Pool | Configure in miner |
| Mineur | Custom |
| Nom | `bbclan` |
| Installation URL | `https://github.com/Driccine/hiveos-custom-miners/releases/download/bbc-v0.1.2-hive.2/bbclan-0.1.2_hive.2.tar.gz` |
| Algorithme | `progpow` |
| Wallet et worker | `%WAL%` |
| Pool URL | IPv4 privée RFC 1918 du serveur suivie de `:3333` |
| Pass | `x` |
| Extra | `--devices all` ou une sélection comme `--devices 0,2` |

## Contrôles sur le rig

```bash
tail -f /var/log/miner/bbclan/bbclan.log
```

A, R et S correspondent aux shares acceptées, rejetées et périmées.
Le total des erreurs remonté à HiveOS combine R et S. Les relevés âgés de plus de 35 s sont ignorés.
Un processus et une connexion par carte NVIDIA éligible. Les noms de worker sont dérivés du rig
et de l’indice OpenCL, par exemple `rig01-g0`. Vérifier les plafonds de connexions du serveur.
Pour lister les cartes, arrêter d’abord le mineur LAN puis lancer `/hive/miners/custom/bbclan/h-check.sh`.

Linux x86_64, Bash, Python 3.6+, jq, curl, tar, flock, sha256sum, pilote NVIDIA avec OpenCL,
environ 6 Go de VRAM ou plus, HTTPS sortant et TCP 3333 vers le serveur privé.
L’API locale du mineur reste sur 127.0.0.1 avec une session distincte par GPU.
Aucune modification de pilote ni de paramètres de puissance.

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
