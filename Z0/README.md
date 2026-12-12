# Z0 · QPoW pour HiveOS NVIDIA

Version expérimentale **1.0.0_hive.2** pour Linux x86-64. [Télécharger la Flight Sheet](https://github.com/Driccine/hiveos-custom-miners/releases/download/z0-v1.0.0-hive.2/Flight-Sheet-Z0.json) · [Archive et empreintes](https://github.com/Driccine/hiveos-custom-miners/releases/tag/z0-v1.0.0-hive.2)

## Installation sur un rig

1. Sur [Start mining](https://pool.z0.network/start), colle l’adresse publique de réception Z0 mainnet de ton wallet. Clique sur **Get worker ID** une seule fois. Si tu as déjà un identifiant enregistré, réutilise-le. Ne communique jamais ta phrase de récupération.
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
| Installation URL | `https://github.com/Driccine/hiveos-custom-miners/releases/download/z0-v1.0.0-hive.2/z0-miner-1.0.0_hive.2.tar.gz` |
| Hash algorithm | `qpow` |
| Wallet and worker template | `%WAL%.%WORKER_NAME%` |
| Pool URL | `https://pool.z0.network` |
| Pass | `x` |
| Extra config arguments | `--engine wgpu` |

Le nom du rig accepte 1 à 32 lettres ASCII, chiffres, tirets ou traits de soulignement. Avec le modèle simple `%WAL%`, le script prend WORKER_NAME, RIG_NAME ou le nom Linux. L’identifiant enregistré donne l’argument `--account <worker-id>.<rig>`. La pool peut accepter des shares d’un identifiant inconnu sans les créditer. Le démarrage s’arrête si l’API ne confirme pas le Worker ID.

L’adresse complète mainnet `z01…` de 2 873 caractères reste acceptée sous réserve du contrôle Bech32m, si HiveOS la transmet en entier. Dans ce cas, le mineur demande une inscription à chaque démarrage. Privilégie le Worker ID pour conserver le même suivi. Le format court du wallet est différent du Worker ID.

## Réseau et GPU

- Le mineur demande au site officiel le serveur, le port, l’empreinte du certificat et le jeton QPoW. HTTPS sortant sur 443 puis QUIC/UDP vers le serveur annoncé. Le 12 décembre 2026 la pool indiquait `mine.z0.network:7777`. Laisse le champ Pool URL en HTTPS.
- Profil prévu pour le pilote 550.142 avec Vulkan NVIDIA fonctionnel. Python 3.8+, certificats HTTPS et GLIBC cible 2.31. Le numéro de pilote seul ne garantit pas la présence du chargeur Vulkan ni du pilote Vulkan NVIDIA.
- Les cartes NVIDIA dédiées sont sélectionnées par défaut. Pour en limiter le nombre, utilise par exemple `--engine wgpu --devices 0,1` après lecture de la liste des périphériques. Les index wgpu peuvent différer de nvidia-smi.
- Profil facultatif `--engine cuda` pour pilote 580 ou plus récent avec la bibliothèque NVRTC selon les [prérequis amont](https://github.com/z0-Network/z0-Miner/tree/v1.0.0). Le lanceur HiveOS ne bascule jamais sur le CPU. Il ne modifie ni pilotes, ni fréquences, ni puissance.
- Les débits mesurés sont transmis toutes les 10 s dans l’ordre des cartes initialisées par le moteur. Le total est la somme des compteurs. Aucun rattachement PCI n’est déduit. Les shares acceptées et refusées sont comptées pour le rig. Une mesure vieille de plus de 45 s est écartée.

## Diagnostic

Après installation, la première commande liste les cartes et contrôle la découverte HTTPS sans démarrer le minage. La seconde affiche les mesures récentes. Évite de partager des journaux contenant ton adresse ou ton identifiant.

```bash
bash /hive/miners/custom/z0-miner/h-check.sh
grep -E 'Z0_HIVE|shares sent|error|rejected|connection ended' /var/log/miner/custom/z0-miner.log | tail -n 25
```

Si le débit reste à zéro, vérifie que le moteur voit des cartes NVIDIA et que le trafic UDP sortant vers la destination publiée est autorisé. Si `ok` reste à zéro, contrôle la connexion et les éventuels rejets. Le débit local seul ne confirme aucun crédit.

## Construction et validation

[Source officielle Apache-2.0](https://github.com/z0-Network/z0-Miner/tree/f8e739e25091576f234e69983d4efab10f2171db) recompilée avec `per-gpu.patch`. Le correctif relève les compteurs par GPU, filtre les périphériques Vulkan et ajoute les mesures au journal. Il conserve les kernels, la recherche de nonces et le protocole de soumission. Aucun frais ajouté par cette intégration. La [pool](https://pool.z0.network/start) publie ses frais et ses règles PPLNS. Les paiements sont en Z0.

```bash
bash Z0/build.sh build-z0
bash Z0/package.sh build-z0 dist-z0
```

Le fichier BUILD.txt indique les dépendances et l’empreinte du binaire. La publication inclut le code source amont modifié, les notices et SHA256SUMS. Les scripts HiveOS sont dans ce dossier au même tag. Pour vérifier tous les fichiers téléchargés ensemble, exécute `sha256sum -c SHA256SUMS`.

Les tests couvrent les échanges avec une pool locale simulée, les changements de jobs, la reconnexion, les compteurs, le refus des configurations incorrectes, l’arrêt et la structure de l’archive. La machine de compilation n’a pas de GPU NVIDIA. Le démarrage réel sous HiveOS, le classement physique des cartes, la connexion QUIC au mainnet et les shares créditées restent à confirmer sur le rig.
