# NEMB 1.2.7_cuda12.8_hive.1 — profil Blackwell / HiveOS

Intégration HiveOS du **binaire officiel Nember 1.2.7 CUDA 12.8.1**, avec code
machine `sm_120` vérifié pour les RTX 50xx, dont la RTX 5060 Ti. Les cibles
Turing, Ampere et Ada sont également présentes pour les rigs mixtes.

Il s'agit d'une encapsulation du binaire officiel, sans modification de ses
kernels. L'archive amont est fixée par SHA-256 et correspond au commit
`f73165a8da4d3ab8bfb6cd893684494f4b3ec545`.

## Contrôles effectués

- SHA-256 de l'archive officielle et du binaire livré.
- Présence effective de `sm_120` inspectée avec l'outil NVIDIA cuobjdump vérifié.
- Commandes `--version` et `--help`, dépendances et exigence GLIBC mesurée à 2.29.
- Tests des deux profils de packaging, de la configuration et des statistiques.
- Cohérence du manifest HiveOS, des métadonnées et de la Flight Sheet.

Le binaire officiel embarque aussi OpenCL ; cette intégration force le mode
NVIDIA CUDA (`-U`). Aucun frais développeur supplémentaire n'est ajouté.

## Prérequis et limites

Pour la RTX 5060 Ti : pilote Linux prenant en charge la carte (570.153.02 est
une version vérifiée) et modules noyau NVIDIA **Open**. Le pilote réel du rig
doit être lu sur le rig ; aucune mise à jour automatique n'est effectuée.

**Préversion expérimentale :** les tests GPU et l'acceptation des shares de ce
profil restent à réaliser sur le matériel. Les vecteurs CPU EmberPow n'ont pas
été exécutés par ce workflow d'encapsulation et ne sont pas déclarés validés ici.
Le build CUDA 12.4 publié séparément conserve ses propres résultats de tests.

Les sources exactes, sous-modules, licences, rapports et empreintes sont joints.
L'ancienne release CUDA 12.4 est conservée. Dupliquer une Flight Sheet partagée
avant de sélectionner ce profil uniquement pour le rig concerné.
