# Validation indépendante des shares TenQ

Révision amont : `7eaf02329a3a5d07e3393a46a1ff23106fe14b7e`.
Les tests suivants ne lancent aucun minage sur une pool tierce sans action explicite
de l'opérateur. Aucun résultat GPU n'est déduit des tests CPU ou des fixtures JSON.

## 1. Vecteurs de consensus et Stratum simulé (sans GPU)

Dans le checkout amont avec les patches TRAI appliqués, lancer :

```bash
cargo test --locked --release -p tenrai-tenq --lib the_test_profile_matches_the_vector_file
cargo test --locked --release -p tenrai-mining --lib nonce::tests
cargo test --locked --release -p tenrai-miner --bin tenrai-miner job::tests
cargo test --locked --release -p tenrai-miner --bin tenrai-miner source::stratum::tests
cargo test --locked --release -p tenrai-miner --bin tenrai-miner trai_shares_cpu_rejects_a_corrupted_candidate_and_partitions_39_gpus
```

Vérifier que chaque commande exécute au moins un test (pas simplement « 0 tests »),
et conserve les logs. Le vecteur amont est le fichier
`crates/tenq/vectors/tenq_vectors.json` : il couvre notamment les nonces
0, 1, 255, 256, UINT64_MAX et les mutations d'extranonce, ainsi que plusieurs epochs.
Les tests Stratum comprennent les réponses stale/inconnues, le maintien de la
priorité des blocs, les limites de soumissions, les jobs remplacés, le préfixe
nonce et les refus des chaînes/adresses incorrectes.
Le test ajouté vérifie la séparation des espaces de nonces de 39 GPU, la
validation d'un hash CPU et le refus explicite d'une valeur corrompue.

## 2. Validation GPU stricte

Lancer séparément sur les machines d'essai équipées de NVIDIA (NVRTC actif),
hors horaires de production si besoin. `shares.patch` ajoute deux tests ignorés
par le runner standard : ils **échouent** si aucun GPU CUDA n'est présent, au
lieu de passer sur un skip. Ils vérifient chaque carte CUDA énumérée.

```bash
cargo test --locked --release -p tenrai-miner --bin tenrai-miner trai_shares_cuda_all_cards_development -- --ignored --nocapture --test-threads=1
cargo test --locked --release -p tenrai-miner --bin tenrai-miner trai_shares_cuda_all_cards_mainnet -- --ignored --nocapture --test-threads=1
```

Vérifier tous les modèles cibles : RTX 2080 Ti (sm_75) ; RTX 3060, 3060 Ti et
3070 Ti (sm_86). Le test Mainnet alloue le dataset complet de 2 GiB sur l'hôte
et le GPU, nécessite de la RAM/VRAM disponible et peut prendre du temps.
Les tests comparent chaque hash à la référence CPU, avec des tailles de batch
non multiples de groupe (1, 3, 7, 129), des compteurs proches de UINT64_MAX,
une cible maximale, une cible nulle et une cible égale exactement à un hash
de référence. Ils vérifient les omissions et faux positifs, pas uniquement
les valeurs déjà reconnues comme shares.

Il faut renouveler les essais pour chaque variante CUDA proposée (baseline,
profil optimisé et profils configurables utilisés en production) et comparer
avec la même révision amont et le même pilote. Aucune variante n'est validée
par une autre variante qui passe. Le test strict ajouté valide le mode Full;
le mode Light de repli n'est pas couvert par ce gate GPU multi-cartes, et doit
être validé séparément (test amont `cuda_light_matches_the_cpu`, qui peut
ignorer l'absence de matériel) avant d'être admis en production.

## 3. Essai pool réel et analyse indépendante

Utiliser l'adresse publique de paiement du propriétaire, la pool TLS choisie,
un worker distinct et les mêmes GPU, power limit, clocks, pilote, difficulté
de share (si fixe), version NVRTC et température. Lancer d'abord la version
officielle, puis la candidate, puis répéter en ordre inverse. Ne jamais lancer
deux miners sur les mêmes GPU en même temps. Ne jamais partager de seed,
clé privée ou credentials. Le benchmark synthétique sert à comparer le H/s ;
le résultat de pool est nécessaire pour valider les shares.

Attendre la génération du dataset, le self-test GPU et la stabilisation de la
moyenne 15 minutes. Sur le rig minant, capturer l'API locale, sans exposer
le port (28770 par défaut, adapter selon le config). Activer le mode debug
(`--debug`) et conserver le journal COMPLET dès le démarrage jusqu'à la fin
du test (pas de rotation/troncature). Exemple :

```bash
curl --fail --silent --show-error --max-time 5 http://127.0.0.1:28770/v1/stats > avant.json
# Après au moins 30 minutes stables et les volumes minimaux ci-dessous :
curl --fail --silent --show-error --max-time 5 http://127.0.0.1:28770/v1/stats > apres.json
python3 TRAI/tests/shares_gate.py avant.json apres.json --expected-gpus 5 \
  --debug-log journal-complet.log --log-reviewed
```

Ne pas compter les shares d'un ancien crash ou d'un autre miner : le script
compare les deltas de compteurs par GPU, uptime processus, continuité connexion
et identité de pool/worker/adresse. Il exige le mode Stratum et le protocole
TLS v1/v2 correspondant au schéma URL, une confirmation explicite de la pool
dans le journal et des réponses de shares au niveau DEBUG. Toute ligne
indiquant un candidat bloc ou share ignoré par les limites locales fait échouer
le gate : ces pertes ne sont pas incluses dans les compteurs API.
`--log-reviewed` est une attestation manuelle : ne l'ajouter qu'après avoir
contrôlé la couverture du journal depuis le démarrage, les pertes locales,
les motifs de rejet et les crédits côté pool. Les messages de pertes sont
limités en fréquence dans le code amont; une perte masquée par cette agrégation
reste possible malgré l'absence de ligne, donc la validation n'est pas absolue.
Critères proposés pour cette présélection :
200 acceptations au total, 20 par GPU, 30 minutes, aucun hardware error,
rejet <= 1 % et stale/lost <= 2 %. Ce sont des seuils de présélection, pas
des preuves de conformité ; les ajuster uniquement en documentant le contexte
et ne pas les réduire pour masquer un échec.
Un retour non nul signifie que les preuves sont insuffisantes ou invalides.
Les compteurs `accepted` et `rejected` agrègent aussi les blocs éventuels ;
les stales incluent les soumissions perdues en cas de panne.

Pour publication stable : inspecter les motifs de **tous** rejets dans les
logs côté miner/pool (l'API récente est limitée à 100 événements), aucun doublon,
PoW invalide, nonce incorrect, récompense attribuée au mauvais worker ou
surcroît de rejets par rapport au témoin. Confirmer le crédit de shares côté
pool et l'adresse publique du rig ; le compteur local n'est pas preuve de
paiement. Relever les compteurs toutes les 30 s, la difficulté de share,
les H/s, la puissance par GPU, LA1/5/15 et la stabilité sur au moins 24 h
incluant un changement d'epoch. Une difficulté variable empêche de comparer
directement les seuls nombres de shares acceptées par unité de temps.
Ne pas sacrifier la vérification CPU pour réduire le LA.

## 4. Tests de l'outil d'analyse

```bash
python3 TRAI/tests/shares_gate_test.py
```

Les vingt jeux de test JSON sont purement synthétiques et vérifient le gate :
sample conforme, erreur GPU, rejets, stale, redémarrage, reconnexion, CPU et
OpenCL fallback, insuffisance de shares par carte, totaux incohérents,
compteurs manquants, wallet changé, mode/protocole invalides, TLS manquant,
journal absent ou non revu, autorisation pool absente et pertes locales. Ils ne constituent pas une mesure de minage.

## État sur cette machine

- `git apply --check` du patch sur le fichier exact de la révision épinglée : OK.
- Tests Python synthétiques : 20/20 OK.
- Cargo/Rust et GPU CUDA non disponibles : tests Rust non exécutés ici, aucune
  share réelle ni validation de performance observée.
