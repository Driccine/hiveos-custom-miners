# ATHO · HiveOS et nœud Ubuntu

Version expérimentale 1.0.1_hive.3, x86-64, Python 3.8 ou plus récent, glibc 2.31 ou ultérieure, pilote NVIDIA avec OpenCL opérationnel sur le rig. Atho Core 1.0.1. La fiche VM multi-GPU lance un processus par carte NVIDIA. Le mode GPU interdit le repli en minage CPU. La validation, la gestion OpenCL et les communications utilisent encore le CPU.

## Comparer la charge sur un seul rig

La version hive.3 modifie l’attente du CPU pendant le calcul OpenCL. Le pilote reçoit le travail avant la mise en sommeil du thread. La durée dépend des lots précédents de même taille. Le mineur synchronise toujours l’événement avant la lecture des résultats. Le superviseur évite de réécrire les mesures identiques. La détection des blocs, le noyau de calcul, les plages de travail et les réglages de puissance restent inchangés.

1. Conserver la fiche hive.2 pour revenir en arrière. Relever les débits et le LA sur un rig stable. Le script de mesure de la préversion hive.3 fonctionne aussi sur hive.2, une fois téléchargé et contrôlé avec SHA256SUMS. Lancer `bash h-load.sh 60` depuis le répertoire de téléchargement.
2. Importer la fiche **LOW LA** de hive.3, choisir le même wallet et appliquer uniquement au rig de test. Laisser le profil privé et la VM en place. Vérifier la version dans h-manifest.conf et contrôler que tous les GPU produisent un débit.
3. À réglages identiques, attendre environ dix minutes puis mesurer avec `bash /hive/miners/custom/athosolo/h-load.sh 60`. Comparer la moyenne de charge à une minute, le nombre de cœurs occupés par atho-mine, le temps d’attente des entrées-sorties et le débit à nombre de GPU identique. Un redémarrage ou des données incomplètes justifient une nouvelle mesure. Les moyennes longues conservent une partie de la charge précédente.
4. Si le débit baisse durablement ou si le mineur redémarre, revenir à la [fiche VM hive.2](https://github.com/Driccine/hiveos-custom-miners/releases/download/atho-v1.0.1-hive.2/Flight-Sheet-ATHO-VM.json). Vérifier que la version correspond à la fiche, en particulier si HiveOS réutilise une archive en cache.

Le diagnostic lit les compteurs Linux et les mesures de la fiche VM. Il ne modifie aucun réglage. Le banc de test C++ simule un pilote en attente active. Il ne mesure ni le débit GPU réel ni le LA d’un rig. Aucune valeur cible de LA n’est garantie.

## Passerelle déjà opérationnelle

1. Garder la VM telle quelle si la passerelle de la version hive.1 est opérationnelle. Sur le premier rig, importer **Flight-Sheet-ATHO-VM.json**, sélectionner le wallet ATHO déjà accepté par le nœud et appliquer la fiche. Conserver `%WAL%`, `127.0.0.1:19010` et `--vm --rig auto`. La fiche remplace la fiche active. Contrôler les limites de puissance des cartes avant de démarrer.
2. Chaque rig avec un profil valide dans `/etc/athosolo/rig.json` le réutilise. Un nouveau rig attend le profil. Pour une VM configurée avec `atho-link.sh`, ouvrir son Shell HiveOS root et lancer une fois la commande suivante sur chaque rig sans profil. Remplacer UTILISATEUR et IP_VM par le compte Ubuntu et son IPv4 privée.

```bash
bash /hive/miners/custom/athosolo/h-pair.sh UTILISATEUR@IP_VM
```

3. Vérifier l’empreinte SSH de la VM à la première connexion. Saisir le mot de passe si nécessaire. Le script teste les cartes, récupère le profil via SCP, vérifie la liaison et un modèle de bloc puis compare l’adresse et le mode de la fiche. Il installe le profil avec les droits 600. Une fois « ATHO RIG OK » affiché, le superviseur en attente reprend automatiquement. Un éventuel watchdog externe reste indépendant de cette attente.
4. Vérifier le nombre de GPU, les adresses PCI et les valeurs en MH/s dans `miner`. Utiliser la même fiche sur le rig suivant après vérification. La passerelle hive.1 accepte quatre connexions simultanées. Les requêtes groupées visent à éviter la saturation, sans garantir une capacité illimitée. Déployer progressivement en surveillant les erreurs de liaison.

Les noms Linux de type RingGPU01 à RingGPU127 donnent les numéros 1 à 127. Rig-P1 à Rig-P127 donnent 129 à 255. La casse est ignorée. Pour un autre nom, utiliser par exemple `--vm --rig 128` et attribuer un numéro distinct de 1 à 255 à chaque rig. Aucun registre central ne détecte les doublons. Ne pas dupliquer une fiche à numéro fixe sur deux rigs. Les deux octets hauts du nonce identifient le rig et le GPU. Les 48 bits restants sont parcourus par lots bornés. Une carte ne peut pas déborder dans la plage voisine. L’option historique `--vm` conserve le premier GPU uniquement, avec un départ à zéro.

Le profil contient une clé client TLS commune aux rigs de cette VM. Garder les machines sur le réseau privé et ne jamais publier ce fichier ni le coller dans HiveOS. Le cookie du nœud reste sur la VM. En cas de perte d’un profil, renouveler les certificats et redistribuer les profils des rigs concernés. Le minage solo ne produit aucune share de pool. Vérifier chaque bloc accepté sur la chaîne. Conserver les mots de récupération hors du rig et de la VM.

## VM déjà synchronisée dans ~/atho

Garder le nœud actif, le RPC sur 127.0.0.1:9010 et le répertoire ~/atho/data. Le cookie du nœud doit exister dans data/mainnet. Utiliser uniquement le fichier atho-link.sh de la [préversion](https://github.com/Driccine/hiveos-custom-miners/releases/tag/atho-v1.0.1-hive.3) et comparer son empreinte avec SHA256SUMS. Exécuter sur chaque machine le bloc de téléchargement, puis la commande qui la concerne. Remplacer IP_VM, UTILISATEUR et ADRESSE_ATHO par les valeurs du réseau privé et l’adresse publique déjà configurée.

```bash
base=https://github.com/Driccine/hiveos-custom-miners/releases/download/atho-v1.0.1-hive.3
curl -fsSL "$base/atho-link.sh" -o atho-link.sh && curl -fsSL "$base/SHA256SUMS" -o SHA256SUMS && grep -E '  atho-link.sh$' SHA256SUMS | sha256sum -c -
```

Sur la VM, avec le compte du nœud et sans sudo, exécuter `bash atho-link.sh vm IP_VM ADRESSE_ATHO`. La passerelle vérifie le bénéficiaire, reconfirme cette même adresse, teste l’accès au modèle de bloc et affiche « ATHO VM OK ». Elle se lance manuellement, sans créer de service. Après un redémarrage, relancer le nœud habituel puis `~/atho/bridge/bridge-only.sh on`. Utiliser `status` pour le contrôle et `off` pour arrêter uniquement la passerelle. Les certificats restent sur place. Garder le dossier privé. Prévoir le renouvellement des certificats après 825 jours ou en cas de changement d’IP.

Sur le rig de test, en root, exécuter `bash atho-link.sh rig UTILISATEUR@IP_VM auto`. Contrôler l’empreinte SSH de la VM au premier accès. Le script vérifie l’archive et les GPU NVIDIA, récupère une seule fois le profil confidentiel par SCP, teste le RPC et demande un modèle de bloc. Il conserve le profil dans /etc/athosolo/rig.json uniquement après succès. La fiche active reste inchangée. Le réseau privé doit permettre au rig d’atteindre la VM en SSH et sur TCP 19011. Ne pas publier ces ports sur Internet.

Attendre « ATHO RIG OK ». Dans HiveOS, ajouter si nécessaire le coin ATHO et son wallet avec la même adresse publique. Importer **Flight-Sheet-ATHO-VM.json**, sélectionner le wallet et conserver `%WAL%`, `127.0.0.1:19010` et `--vm --rig auto`. Commencer sur un rig de test. Le port 19010 est local au rig. Le profil confidentiel permet de joindre la passerelle de la VM par TLS mutuel. Ne jamais coller le profil dans la fiche.

## Installation distincte sur une VM vierge

1. Utiliser Ubuntu 20.04 ou plus récent, sur un réseau privé commun au rig et à la VM. Réserver son IPv4 privée. Contrôler l'espace libre pour la croissance de la chaîne. Le nœud a besoin de connexions sortantes. Il ne faut publier aucun port sur Internet.
2. Sur la VM, avec le compte habituel disposant de sudo, télécharger le script et contrôler son empreinte publiée dans la [préversion](https://github.com/Driccine/hiveos-custom-miners/releases/tag/atho-v1.0.1-hive.3). Lire le script puis le lancer avec Bash.

```bash
base=https://github.com/Driccine/hiveos-custom-miners/releases/download/atho-v1.0.1-hive.3
mkdir -p "$HOME/atho-setup" && cd "$HOME/atho-setup" || exit 1
curl -fLSs "$base/install-vm.sh" -o install-vm.sh && curl -fLSs "$base/SHA256SUMS" -o SHA256SUMS && grep -E '  install-vm.sh$' SHA256SUMS | sha256sum -c -
```

```bash
bash install-vm.sh
```

3. Saisir uniquement l'adresse **publique** ATHO mainnet, 53 caractères commençant par A. En cas de plusieurs interfaces, passer aussi `--ip` suivi de l'IPv4 privée de la VM. L'installation crée le compte système atho-vm, les services atho-node et atho-bridge, un répertoire /opt/atho-vm et un stockage séparé /var/lib/atho-vm. Elle peut installer le chargeur OpenCL si une bibliothèque le réclame. Elle refuse d'écraser une installation existante. Les certificats sont générés sur place pour ce premier rig. Le fichier privé ~/atho-rig.json contient la clé du client TLS. Le conserver confidentiel. Les certificats client et serveur durent 825 jours. Prévoir un renouvellement avant expiration ou en cas de changement d'IP.
4. Sur le rig, dans un shell root, remplacer UTILISATEUR et IP_VM par le compte Ubuntu et l'IPv4 du serveur. Vérifier l'empreinte SSH de la VM lors du premier accès. En cas de pare-feu, autoriser TCP 19011 seulement depuis le rig vers l'IP de la VM. Le script ne modifie aucune règle.

```bash
umask 077
install -d -m 700 /etc/athosolo && test ! -e /etc/athosolo/rig.json && scp UTILISATEUR@IP_VM:atho-rig.json /etc/athosolo/rig.json && chmod 600 /etc/athosolo/rig.json
```

5. Dans HiveOS, ajouter le coin ATHO si nécessaire et le wallet avec exactement la même adresse. Importer **Flight-Sheet-ATHO-VM.json**, sélectionner le wallet et conserver `%WAL%` seul, l'URL locale `127.0.0.1:19010` et le paramètre `--vm --rig auto`. Vérifier le nom athosolo et l'URL de l'archive dans Custom. Appliquer à un seul rig de test. L'IP de la VM vient du profil privé. Ne jamais coller ce fichier dans la fiche.

Le RPC administratif reste sur 127.0.0.1:9010 dans la VM. La passerelle du rig sur 127.0.0.1:19010 se connecte au port 19011 de l'IP privée de la VM par TLS mutuel. La passerelle limite les appels au statut du nœud, au travail de minage, à la soumission d'un bloc et au réglage de la seule adresse enregistrée. Le cookie du nœud reste sur la VM. L'adresse publique sert de marqueur de cohérence. L'authentification réseau repose sur les certificats. Arrêter la fiche laisse le nœud en service.

## Contrôles

Pour l’installation avec services sur une VM vierge uniquement, vérifier les services puis chercher `network=atho-mainnet`, `chain_synced=true`, des pairs et une hauteur positive qui progresse.

```bash
systemctl is-active atho-node atho-bridge
sudo -u atho-vm /opt/atho-vm/athod status --network mainnet --rpc-addr 127.0.0.1:9010 --data-dir /var/lib/atho-vm/data
sudo journalctl -u atho-node -u atho-bridge -n 40 --no-pager
```

Sur le rig, consulter `miner` ou `tail -f /var/log/miner/custom/athosolo.log`. Le rig attend la synchronisation du nœud. Les statistiques par carte sont enregistrées dans rate.json et le total en H/s dans rate.txt. En cas de sortie d’un processus ou après 90 secondes sans mesure, le superviseur relance uniquement la carte concernée. Les cartes doivent toutes passer le contrôle initial. Un échantillon de débit mesure les lots terminés sans solution sur au moins cinq secondes. Il expire après 25 secondes. Une ligne `block_mined` signale un bloc soumis avec succès. Vérifier sa présence et sa maturité sur [l'explorateur](https://atho.io/explore/). Le watchdog de hashrate peut se déclencher pendant une synchronisation prolongée. Attendre la synchronisation de la VM avant d'appliquer la fiche.

Pour revenir à la situation initiale, restaurer la précédente fiche HiveOS. Puis, si le nœud doit rester arrêté, exécuter `sudo systemctl disable --now atho-bridge atho-node` sur Ubuntu. Les données restent en place.

## Variante sans VM

**Flight-Sheet-ATHO.json** utilise une seule carte et démarre son propre nœud sur le rig avec stockage dans /var/lib/athosolo. Elle requiert le RPC 127.0.0.1:9010 disponible, le champ d'arguments vide et aucune passerelle. Choisir une seule variante.

## Provenance et limites

- [Atho Core 1.0.1](https://github.com/Atho-Labs/Atho-Core/releases/tag/v1.0.1), commit 4983bd447d2076f195f9e55b595fab81c9eafbbb, Apache-2.0, Copyright (c) Atho contributors. Archive officielle atho-v1.0.1-source.tar.gz, SHA-256 `ec55ecbd2248eaebfc188b1b591d08d6b66f62416f5a37ab074714546f011aa3`. La vérification de l'empreinte contrôle l'intégrité de la source. Vérifier également l'identité de son éditeur de façon indépendante.
- Le correctif pci.patch sélectionne le GPU NVIDIA par son adresse PCI avec OpenCL. work_slot.rs borne les lots. Le correctif gpu-only.patch modifie le contrôleur Rust. Il empêche le repli en minage CPU lorsque le GPU est imposé et ajoute un compteur de débit. Le noyau OpenCL et les règles de validation restent ceux d'Atho. Aucun frais ajouté par l'adaptateur.
- Pour reconstruire, utiliser Linux x86-64, Docker, rustup, Python 3, OpenSSL, patch, jq, binutils et curl. À la racine du dépôt, exécuter `python3 -B -m unittest discover -s ATHO/tests -v` puis `bash ATHO/build.sh`. Le compilateur est Rust 1.95.0. Les empreintes de distribution figurent dans SHA256SUMS. Les tests utilisent des processus simulés et des certificats temporaires en local. L'import depuis le panneau HiveOS, le matériel NVIDIA, la synchronisation réelle et l'acceptation d'un bloc restent à valider sur le site.
