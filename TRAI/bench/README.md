# TenQ : mesure A/B reproductible

Le benchmark synthétique de Tenrai utilise un job local : **il ne prouve pas l'acceptation des shares par une pool**. L'outil `benchmark.py` observe le miner déjà démarré, sans lancer ni arrêter de mineur, sans modifier les pilotes, les fréquences ou les limites de puissance. Python 3 (bibliothèque standard); `nvidia-smi` pour identifier les cartes et mesurer leur télémétrie; Linux `/proc` pour l'activité CPU.

## Vérification synthétique

1. Sur un seul rig, arrêter proprement le mineur concurrent et garder la même version de pilote, NVRTC, les mêmes GPU, réglages d'horloge, limites de puissance et paramètres d'intensité (ou autotune identique). Ne pas exécuter A et B simultanément.
2. Préparer un fichier JSON vide `{}` pour éviter la lecture automatique d'un config pool. Depuis un dossier de travail distinct, démarrer A avec le binaire officiel et ce fichier :
   ```bash
   printf '{}\n' > benchmark-empty.json
   /chemin/stock/tenrai-miner --config "$PWD/benchmark-empty.json" --benchmark mainnet --gpu-only \
     --backend cuda --no-fallback --tenq-mode full --api-bind 127.0.0.1:28770 --no-dashboard
   ```
   Attendre la fin de construction du dataset et le démarrage effectif sur toutes les cartes.
3. Depuis un autre terminal, relever pendant 20 minutes après 2 minutes d'échauffement. Le PID du processus mineur est facultatif; avec `--pid PID`, son CPU est mesuré également (100 % = un cœur logique).
   ```bash
   python3 TRAI/bench/benchmark.py capture --label stock --warmup 120 --duration 1200 \
      --interval 10 --output stock.json
   ```
4. Arrêter A (Ctrl+C dans le premier terminal), laisser le rig refroidir si nécessaire et lancer B, binaire optimisé, avec exactement les mêmes arguments. Les différentes valeurs d'environnement propres à l'optimisation doivent être notées. Capturer B :
   ```bash
   python3 TRAI/bench/benchmark.py capture --label opt --warmup 120 --duration 1200 \
      --interval 10 --output opt.json
   python3 TRAI/bench/benchmark.py compare stock.json opt.json --output comparaison.json
   ```
5. Répéter dans l'ordre B/A puis comparer les résultats : température, hashrate H/s individuel et total, consommation W, efficacité H/s/W, LA 1/5/15. Identifier séparément les temps de build dataset (journal du mineur), car la capture commence après la construction. Le LA inclut la charge de tout le rig; ce n'est pas le pourcentage CPU du mineur.

## Vérification live pool, séparée

Sur le même rig, employer deux essais séquentiels avec une adresse de paiement propre au rig et une pool identique, difficulté de shares fixe si supportée, et les mêmes plages horaires autant que possible. Répéter les captures avec `--mode pool`, utiliser des sorties différentes de celles du benchmark synthétique et observer suffisamment longtemps pour obtenir des shares acceptées (prolonger si nécessaire). Vérifier sur l'API du mineur **et** côté pool les shares acceptées, rejetées, stale et erreurs matérielles. Un essai sans shares acceptées ne valide pas le miner. Le réseau et la difficulté variant, comparer les rejets en proportion du total et ne pas assimiler directement le nombre de shares au hashrate.

## Interprétation et limites

- Le hashrate API est en **H/s** et le hashrate moyen sur une minute est utilisé pour les médianes; ne pas mélanger H/s et MH/s.
- Les cartes sont rapprochées par le bus PCI décimal de l'API et le bus PCI hexadécimal NVIDIA; les bus ambigus ne sont jamais associés arbitrairement.
- Les métriques indisponibles restent null; aucune valeur fictive n'est utilisée. Les captures n'enregistrent ni adresse de wallet ni mot de passe de la pool.
- Le ratio H/s/W est calculé à partir du hashrate médian et de la puissance médiane NVIDIA, sans mesurer la puissance à la prise.
- Un changement de profil full/light, de pilote, d'horloge, de périphérique, de backend ou d'époque entraîne un avertissement; les conditions identiques restent à confirmer par l'opérateur. Aucun changement de matériel ni d'overclock n'est automatique.
- L'indicateur LA1 ≤ 3 utilise la médiane de la période mesurée et ne garantit pas les pics ni le LA5/15. Examiner aussi la charge pendant la génération initiale et le renouvellement du dataset.
- Les rapports JSON ne sont jamais écrasés par l'outil.
- Test local sans GPU : `python3 TRAI/tests/test_benchmark.py -v`.
