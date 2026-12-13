# Provenance et licences

Le moteur ShbeebHash, son client de pool et ses kernels sont les sources officielles
de [shbeeb-chain](https://github.com/shbeebsloan-cyber/shbeeb-chain), revision
`8ba9ff2b69123431e997e1b1d61c3c908ba2fee8`. Les trois fichiers sont redistribues
sans modification. La licence MIT amont se trouve dans `miner/COPYING` et leurs
empreintes SHA-256 dans `miner/UPSTREAM.json`.

Le superviseur, le bootstrap et les scripts HiveOS sont une integration distincte.
Ils ne modifient pas la preuve de travail et n'ajoutent pas de frais developpeur.
Les frais de la pool s'appliquent selon ses propres conditions.

Le premier demarrage telecharge directement les composants ci-dessous dans un
runtime prive au mineur. Chaque archive est epinglee par version, URL, taille et
SHA-256 dans `dependencies.json`. Les fichiers de licence de ces composants sont
conserves dans leurs archives et repertoires `site-packages/*dist-info`.

| Composant | Origine | Licence / conditions |
|---|---|---|
| CPython portable | astral-sh/python-build-standalone | PSF et licences des dependances incluses |
| NumPy | numpy.org / PyPI | BSD-3-Clause et licences embarquees |
| CuPy | cupy.dev / PyPI | MIT |
| fastrlock | PyPI | MIT |
| CUDA runtime, NVRTC, cuBLAS | Paquets NVIDIA officiels sur PyPI | Conditions NVIDIA incluses dans les wheels |

Aucun pilote NVIDIA n'est installe ou remplace par ce package. Le runtime CUDA
12.8 est prive; la ligne CUDA de `nvidia-smi` decrit la capacite du pilote du rig.
