# TRAI — TenQ expérimental NVIDIA (0.1.0_hive.1)

**Non publié, non validé sur GPU réel.** Intégration HiveOS et MinerOS Linux x86_64.
Base Apache-2.0 : https://github.com/Tenrai-Technologies-Official/tenrai,
commit `7eaf02329a3a5d07e3393a46a1ff23106fe14b7e`. Aucun devfee ajouté.
Le build inclut la licence et le source modifié séparément. Pas de binaire ou de
lien de release tant que le build et les essais n'ont pas réussi.

## Audit et modifications

- TenQ : dataset 2 GiB, scratchpad 4 KiB par tentative, 32 lanes,
  128 rounds et templates recompilés pour chaque epoch. Cible mémoire et occupation.
- CUDA : SM 7.5 (2080 Ti), SM 8.6 (3060, 3060 Ti, 3070 Ti).
  Le code amont utilise déjà NVRTC par architecture et CUDA blocking sync.
  Sur Ampere, remplacement de la réduction XOR à cinq shuffles par
  `__reduce_xor_sync`. Turing conserve la réduction shuffle. Les barrières
  scratchpad restent intactes.
- `TENQ_CUDA_HPB=2|4|8` ajuste les warps par bloc (4 par défaut). Le
  code hôte et les kernels gardent la même géométrie. Tester chaque valeur
  par GPU homogène avant d'en faire un réglage permanent.
- `TENQ_CUDA_NATIVE_XOR=0` désactive la réduction native pour comparaison
  sur Ampere; `1` est le défaut.
- CPU : `--gpu-only` empêche le minage CPU. Construction du dataset limitée
  à 1 thread sur 1–2 vCPU et 2 threads sur 3+ vCPU par défaut;
  `TENQ_BUILD_THREADS=N` règle cette limite. La validation CPU des shares
  et la vérification d'epoch restent intactes. Préfetch conservé, son
  temps de construction peut augmenter.
- Ne pas supprimer la vérification des shares, modifier la difficulté à
  l'insu de la pool ou limiter artificiellement les nonces trouvés.
- API locale en lecture seule : `127.0.0.1:28770/v1/stats`.

## Build de test (aucune installation automatique sur les rigs)

Sur Linux x86_64 avec git, Rust via rustup (version pin du dépôt amont),
clang/libclang-dev, C/C++, pkg-config et dépendances amont :
```bash
./TRAI/build.sh
```

Le script construit le binaire officiel et le candidat avec les mêmes
dépendances verrouillées. Il applique les patches et les tests, lance
les tests Rust non ignorés et produit un package d'essai, le binaire
baseline et le source patché avec SHA-256 dans `TRAI/dist/`.
Le script ne télécharge pas de binaire NVIDIA non vérifié. Le rig doit
posséder un pilote NVIDIA compatible (R550+, cible 550.142), NVRTC 12.4
(`libnvrtc.so.12`, et builtins correspondants), et les libs système
requises. Vérifier `ldd`, `ldconfig -p | grep nvrtc` et les versions GLIBC
du build sur chaque OS. Aucune modification du pilote ni des overclocks.
La CI construit sur Ubuntu 20.04 pour viser GLIBC 2.31; compatibilité
HiveOS plus ancienne non garantie. La CI n'effectue aucune release.

## Flight Sheet HiveOS

Custom miner **tenrai-miner-opt** ; version **0.1.0_hive.1** ;
algorithme **tenq** ; wallet/worker **%WAL%.%WORKER_NAME%** ;
pool PPS européenne `stratum+tls://nushypool.com:40019` ;
SOLO `stratum+tls://nushypool.com:45019`.
Adresse TRAI mainnet (trai1…), mot de passe selon pool. Une URL d'asset
réel sera renseignée seulement après validation et autorisation de
publication. Ne pas utiliser un lien de release hypothétique.
Les mêmes scripts et binaire Linux sont utilisables sur MinerOS; API
et arrêt doivent encore être vérifiés sur le dashboard réel.

## Benchmark (protocole)

A/B : même GPU, driver, runtime CUDA, pool, clocks/power, température,
difficulté si possible. GPU-only, mode full, CUDA strict. Démarrer
séparément les binaires A et B, jamais simultanément sur les mêmes GPU.

1. Tester CUDA synthétique (sans paiement) en mode mainnet :
   `--benchmark mainnet --gpu-only --backend cuda --no-fallback --tenq-mode full --api-bind 127.0.0.1:28770`.
2. Attendre la construction du dataset et l'autotune, puis 20 minutes
   minimum en régime stabilisé. Comparer les H/s, H/s/W et LA 1/5/15.
3. Refaire en pool avec le même worker et les mêmes conditions; attendre
   suffisamment de shares. Relever acceptées, rejetées, erreurs hardware,
   transitions de jobs et événements epoch. Ne pas attribuer une variation
   de shares au kernel sans normaliser difficulté et durée.
4. Sur 2080 Ti tester HPB 2/4/8 ; sur Ampere tester XOR 0/1 puis HPB
   2/4/8. Répéter trois fois, comparer médianes.
5. RingGPU01 (2 vCPU) : mesurer LA1 autour de 3 ou moins en régime stable,
   pas une garantie. Surveiller LA5/15 et la période de préfetch/epoch.
6. Critères avant stable : aucune erreur de hash, GPU tous détectés,
   tous les tests de shares stricts réussis, connexion pool TLS, shares
   acceptées sur les 4 modèles, stats par GPU/PCI exactes, 24 h sans crash
   et absence de dégradation significative du hashrate/rejets.

L'objectif est de mesurer avant toute optimisation publiée. Aucun chiffre
de gain, de hashrate ou de consommation n'a été validé dans cet environnement.

### Collecte A/B et validation des shares

Dans le dossier du dépôt :
```bash
python3 TRAI/bench/benchmark.py capture --label stock --mode synthetic --duration 1200 --warmup 120 --output stock.json
# Arrêter le baseline et démarrer le candidat dans les mêmes conditions.
python3 TRAI/bench/benchmark.py capture --label opt --mode synthetic --duration 1200 --warmup 120 --output opt.json
python3 TRAI/bench/benchmark.py compare stock.json opt.json
```

Utiliser `--mode pool` pour la variante pool, en conservant les mêmes réglages.
Voir aussi [le guide benchmark](bench/README.md). Le benchmark lit seulement l'API locale, /proc et nvidia-smi, sans toucher
aux pilotes, overclocks ou processus du miner. Voir le protocole détaillé
[shares-validation.md](tests/shares-validation.md) : tests stricts, contrôles
pool avant/après et critères d'arrêt. Le test offline est reproductible via :
```bash
python3 -m unittest discover -s TRAI/tests -p 'test_*.py' -v
python3 -m unittest discover -s TRAI/tests -p '*_test.py' -v
```
