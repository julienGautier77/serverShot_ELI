# serverShot_ELI

Serveur des numéros de tir ELI.

- Lit la carte NI (nidaqmx, Dev1/ctr0) et incrémente le numéro de tir à chaque trigger.
  Sans nidaqmx ou sans carte, le serveur tourne quand même : le bouton `Test Trig` simule un tir.
- Publie les événements en ZMQ (SHOOT, CONFIG, REGISTERED, HEARTBEAT, CAMERA play/stop)
  aux clients : visu (`WinOption.py`, Options > serveur) dans camera, hamamatsu2...
- Serveur TCP/IP pour LabVIEW.

## Lancement
    python serverShotELI.py

## Configuration (propre à la machine, pas dans git)
Copier `configTir.ini.example` en `configTir.ini` puis régler :
`pathMain` (dossier des données), `shootNumber`, et les ports
(`pub_port`, `sub_port`, `rep_port`, `tcpip_port`).

## Enregistrement local ou sur le serveur
Case `Local` (cochée par défaut, mémorisée dans `local` du `configTir.ini`) :
- cochée : chaque visu enregistre sur son propre ordi, dans le path réglé dans visu.
  Le serveur n'envoie pas de path (seulement le numéro de tir et l'autosave).
- décochée : le serveur envoie à chaque visu le dossier `pathMain/AAAA_MM_JJ/<nom visu>`
  (disque partagé accessible par tous les ordis).

## Dépendances
PyQt6, qdarkstyle, pyzmq, nidaqmx (optionnel)

    python -m pip install PyQt6 qdarkstyle pyzmq

## Carte NI et nidaqmx sous Windows (optionnel)
Le serveur compte les fronts descendants du trigger sur le compteur `Dev1/ctr0` de la carte NI
(bibliothèque [nidaqmx-python](https://github.com/ni/nidaqmx-python)).
Sans carte ni nidaqmx, le serveur fonctionne quand même : le bouton `Test Trig` simule un tir.

1. **Python** : nidaqmx demande CPython 3.11 ou plus récent.
2. **Paquet Python** :

        python -m pip install nidaqmx

3. **Driver NI-DAQmx** (obligatoire pour utiliser la carte), au choix :
   - `python -m nidaqmx installdriver` : télécharge et lance l'installateur en ligne de ni.com ;
   - ou télécharger la dernière version de NI-DAQmx sur <https://www.ni.com/downloads/>.
     NI recommande d'installer aussi le paquet NI Certificates ; les « Additional items » ne sont pas nécessaires.

   Toutes les versions de NI-DAQmx sont acceptées, mais les plus anciennes n'ont pas toutes les fonctions.
   Vérifier que la carte est compatible : <https://www.ni.com/r/hw-support>.
4. **Brancher la carte** puis l'ouvrir dans **NI MAX** (installé avec le driver),
   rubrique Devices and Interfaces :
   - la carte doit s'appeler `Dev1` (sinon la renommer dans NI MAX, ou changer `channel` dans la classe `NIDAQ`) ;
   - `Self-Test` pour vérifier qu'elle répond ;
   - `Device Pinouts` pour trouver la broche d'entrée du compteur 0 (ctr0) où brancher le trigger.
5. **Vérifier depuis Python** que la carte est vue :

        python -c "import nidaqmx.system as s; print([d.name for d in s.System.local().devices])"

   Au lancement du serveur, la ligne `NI card :` affiche `Dev1/ctr0 ready` en vert si tout va bien,
   ou l'erreur en orange.

Sans carte physique, on peut créer une carte simulée dans NI MAX
(Devices and Interfaces > Create New > Simulated NI-DAQmx Device) pour tester l'installation.
